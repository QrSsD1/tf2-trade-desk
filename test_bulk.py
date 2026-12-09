import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from test_notify import chimes
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from bulk_sell import ROBO_SKUS, bulk_totals, source_summary, plan_part, buyer_totals, scan_robo, recheck_fill, valid_bids, count_robo_parts
from market import Listing, MarketError

RATE = Decimal(675)  # 75 ref per key
NOW = time.time()
SKU = "5700;6"
NAME = ROBO_SKUS[SKU]


def bid(metal, stock, seller="Bot", source="everyday.tf", steamid="", updated=None, keys=0):
    return Listing("buy", {"keys": keys, "metal": metal}, seller, source, f"https://x/{seller}",
                   steamid=steamid, stock=stock, updated=updated)


class BulkPlanTests(unittest.TestCase):
    def test_best_bid_is_filled_first_and_rest_goes_to_next_buyer(self):
        offers = [bid(2.88, 5, "Low"), bid(3.11, 5, "High"), bid(3.00, 5, "Mid")]
        plan = plan_part(SKU, NAME, 8, offers, RATE, NOW)
        self.assertEqual([(f.offer.seller, f.quantity) for f in plan.fills], [("High", 5), ("Mid", 3)])
        self.assertEqual((plan.sold, plan.unsold), (8, 0))
        self.assertEqual(plan.revenue_scrap, 5 * 28 + 3 * 27)

    def test_pieces_without_confirmed_capacity_stay_unsold(self):
        plan = plan_part(SKU, NAME, 12, [bid(3.00, 5, "A"), bid(2.88, None, "Unknown")], RATE, NOW)
        self.assertEqual((plan.sold, plan.unsold), (5, 7))

    def test_stale_zero_stock_own_and_non_pure_orders_are_ignored(self):
        old = "2026-01-01T00:00:00Z"
        offers = [bid(9, 5, "Stale", updated=old), bid(9, 0, "Empty"), bid(9, 5, "Me", steamid="76561190000000001"),
                  Listing("sell", {"metal": 9}, "Seller", "everyday.tf", "u", stock=5),
                  Listing("buy", {"metal": 9, "usd": 1}, "Cash", "x", "u", stock=5), bid(3, 5, "Good")]
        kept = valid_bids(offers, NOW, 72, own_steamid="76561190000000001")
        self.assertEqual([o.seller for o in kept], ["Good"])

    def test_single_buyer_ranking_sums_all_parts_one_buyer_takes(self):
        bids = {"5700;6": [bid(3.00, 5, "Crate", "Crate.tf"), bid(3.11, 2, "Bot")],
                "5701;6": [bid(3.00, 5, "Crate", "Crate.tf")]}
        owned = {"5700;6": 4, "5701;6": 4}
        totals = buyer_totals(owned, bids, RATE)
        self.assertEqual((totals[0].source, totals[0].pieces), ("Crate.tf", 8))
        self.assertEqual(totals[0].revenue_scrap, 8 * 27)
        self.assertEqual(totals[1].pieces, 2)  # the bot only wants 2 of the 4

    @patch("bulk_sell.collect_listings")
    def test_only_owned_parts_are_looked_up(self, collect):
        collect.return_value = ([bid(3.00, 5)], [], [])
        scan = scan_robo({"5700;6": 3, "5701;6": 0}, RATE)
        self.assertEqual(collect.call_count, 1)
        self.assertEqual(scan.plans[0].sold, 3)
        with self.assertRaises(MarketError):
            scan_robo({"5700;6": 0}, RATE)

    @patch("bulk_sell.collect_listings")
    def test_recheck_requires_same_price_and_enough_capacity(self, collect):
        original = bid(3.00, 5, "Bot")
        plan = plan_part(SKU, NAME, 5, [original], RATE, NOW)
        collect.return_value = ([bid(3.00, 5, "Bot")], [], [])
        self.assertEqual(recheck_fill(plan, plan.fills[0], RATE).seller, "Bot")
        collect.return_value = ([bid(2.88, 5, "Bot")], [], [])
        with self.assertRaises(MarketError):
            recheck_fill(plan, plan.fills[0], RATE)
        collect.return_value = ([bid(3.00, 2, "Bot")], [], [])
        with self.assertRaises(MarketError):
            recheck_fill(plan, plan.fills[0], RATE)


def robo_inventory(counts, nontradable=0, uncraftable=0):
    """Raw Steam inventory data: counts maps defindex -> pieces."""
    assets, descriptions, n = [], {}, 0
    def add(name, definition, amount, tradable=1, lines=()):
        nonlocal n
        n += 1
        classid = str(1000 + n)
        descriptions[(classid, "0")] = {"classid": classid, "instanceid": "0", "tradable": tradable, "market_hash_name": name,
                                        "app_data": {"def_index": str(definition), "quality": "6"},
                                        "descriptions": [{"value": x} for x in lines]}
        assets.append({"assetid": str(n), "classid": classid, "instanceid": "0", "amount": str(amount)})
    for definition, amount in counts.items():
        add(ROBO_SKUS[f"{definition};6"], definition, amount)
    if nontradable:
        add(ROBO_SKUS["5700;6"], 5700, nontradable, tradable=0)
    if uncraftable:
        add("Non-Craftable " + ROBO_SKUS["5700;6"], 5700, uncraftable, lines=["( Not Usable in Crafting )"])
    add("Mann Co. Supply Crate Key", 5021, 3)
    return assets, descriptions


class TotalTests(unittest.TestCase):
    def test_total_adds_every_fill_and_counts_unsold_pieces(self):
        a = plan_part(SKU, NAME, 8, [bid(3.11, 5, "High"), bid(3.00, 5, "Mid")], RATE, NOW)
        b = plan_part("5705;6", "Other", 4, [], RATE, NOW)
        totals = bulk_totals([a, b])
        self.assertEqual((totals["owned"], totals["sold"], totals["unsold"]), (12, 8, 4))
        self.assertEqual(totals["revenue"], 5 * 28 + 3 * 27)
        self.assertEqual(totals["average"], Decimal(5 * 28 + 3 * 27) / 8)

    def test_higher_but_excluded_bids_are_reported_with_the_reason(self):
        old = "2026-01-01T00:00:00Z"
        offers = [bid(3.11, 5, "Stale", updated=old), bid(3.50, None, "Unconfirmed"), bid(3.00, 5, "Good"),
                  bid(2.00, 5, "Lower", updated=old)]
        plan = plan_part(SKU, NAME, 4, offers, RATE, NOW)
        self.assertEqual(plan.fills[0].offer.seller, "Good")
        reasons = {o.seller: why for o, why in plan.skipped}
        self.assertEqual(reasons, {"Stale": "älter als der gewählte Zeitraum", "Unconfirmed": "Menge nicht bestätigt"})


class SourceSummaryTests(unittest.TestCase):
    def test_summary_counts_read_parts_and_keeps_reasons_for_unreadable_sites(self):
        from marketplaces import SourceReport
        reports = (SourceReport("everyday.tf", "Abgefragt", "", 3, "u"),
                   SourceReport("STN.Trading", "Pausiert", "Zu viele Anfragen", 0, "s"))
        plans = [plan_part(SKU, NAME, 1, [], RATE, NOW, sources=reports),
                 plan_part("5701;6", "B", 1, [], RATE, NOW, sources=reports)]
        summary = source_summary(plans)
        self.assertEqual((summary["everyday.tf"]["read"], summary["everyday.tf"]["bids"]), (2, 6))
        self.assertEqual(summary["STN.Trading"]["read"], 0)
        self.assertIn("Pausiert", summary["STN.Trading"]["other"])


class CountTests(unittest.TestCase):
    def test_counts_tradable_craftable_parts_only_and_ignores_other_items(self):
        assets, descriptions = robo_inventory({5700: 4, 5705: 7}, nontradable=2, uncraftable=1)
        counts, uncraftable, nontradable = count_robo_parts(assets, descriptions)
        self.assertEqual(counts, {"5700;6": 4, "5705;6": 7})
        self.assertEqual((uncraftable, nontradable), (1, 2))


class BulkViewTests(unittest.TestCase):
    ID = "76561199100000000"

    def run_view(self, collect, pages, extra=None):
        app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
        app.radio(key="desk_mode").set_value("Robo-Teile verkaufen").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.number_input), 0)  # nothing has to be typed in
        app.text_input(key="robo_profile").set_value(self.ID).run()
        next(b for b in app.button if b.label == "Inventar lesen und beste Angebote suchen").click().run()
        return app

    @patch("bulk_view.reference_price", return_value={"buy": {"metal": 73}, "sell": {"metal": 75}})
    @patch("bulk_view.load_inventory_pages")
    @patch("bulk_sell.collect_listings")
    def test_one_click_reads_inventory_and_links_the_highest_offer_per_part(self, collect, pages, key):
        pages.return_value = robo_inventory({5700: 8})
        from marketplaces import SourceReport
        collect.return_value = ([bid(3.00, 5, "Bot A"), bid(3.11, 5, "Bot B"), bid(2.88, 20, "Bot C")], [],
                                [SourceReport("everyday.tf", "Abgefragt", "", 3, "u"),
                                 SourceReport("STN.Trading", "Nicht erreichbar", "429", 0, "s")])
        app = self.run_view(collect, pages)
        self.assertFalse(app.exception)
        self.assertTrue(any("STN.Trading" in w.value for w in app.warning))
        self.assertEqual(collect.call_count, 1)  # only the part that is actually owned is looked up
        metrics = {m.label: m.value for m in app.metric}
        self.assertEqual(metrics["Stücke verkauft"], "8 von 8")
        self.assertEqual(metrics["Gesamterlös"], "24,55 Ref")  # 5 x 3,11 + 3 x 3,00
        table = next(d.value for d in app.dataframe if "Höchster Preis pro Stück" in d.value.columns)
        self.assertEqual(list(table["Käufer"])[0], "Bot B")
        self.assertEqual(table.iloc[0]["Angebot"], "https://x/Bot B")
        self.assertEqual(table.iloc[0]["Im Inventar"], 8)
        self.assertEqual(table.iloc[-1]["Teil"], "SUMME")
        self.assertEqual(table.iloc[-1]["Erlös für alle Stücke"], "24,55 Ref")
        panel = next(d.value for d in app.dataframe if "Status" in d.value.columns)
        self.assertIn("everyday.tf", list(panel["Seite"]))
        self.assertEqual(len(chimes(app)), 1)

    @patch("bulk_view.reference_price", return_value={"buy": {"metal": 73}, "sell": {"metal": 75}})
    @patch("bulk_view.load_inventory_pages")
    @patch("bulk_sell.collect_listings")
    def test_no_robo_parts_says_so_without_searching(self, collect, pages, key):
        pages.return_value = robo_inventory({})
        app = self.run_view(collect, pages)
        self.assertFalse(app.exception)
        collect.assert_not_called()
        self.assertTrue(any("keine handelbaren" in i.value for i in app.info))

    @patch("bulk_view.load_inventory_pages", side_effect=MarketError("Steam begrenzt (429)."))
    def test_steam_failure_without_earlier_inventory_shows_the_reason(self, pages):
        app = self.run_view(None, pages)
        self.assertFalse(app.exception)
        self.assertTrue(any("429" in e.value for e in app.error))


if __name__ == "__main__":
    unittest.main()
