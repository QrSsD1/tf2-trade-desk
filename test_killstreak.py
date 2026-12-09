import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from localization import compose_search, infer_killstreak, killstreak_tier, parse_search
from market import Listing, MarketError, collect_listings, search_variants
from marketplaces import NotListed, crate_listings, parse_stn
from profit_scanner import CATEGORIES, candidate_items, in_category, weapon_tier
from scan_job import full_pool
from steam_inventory import parse_inventory

ID = '76561199100000000'
NOW = 1_800_000_000


class ParseTests(unittest.TestCase):
    def check(self, text, tier, quality, base, full):
        parsed = parse_search(text)
        self.assertEqual((parsed["tier"], parsed["quality"], parsed["base"]), (tier, quality, base), text)
        self.assertEqual(compose_search(parsed), full, text)

    def test_spellings_of_the_three_tiers(self):
        self.check("Professional Killstreak Rocket Launcher", 3, None, "Rocket Launcher", "Professional Killstreak Rocket Launcher")
        self.check("pro ks rocket launcher", 3, None, "Rocket Launcher", "Professional Killstreak Rocket Launcher")
        self.check("spezialised brass beast", 2, None, "Brass Beast", "Specialized Killstreak Brass Beast")
        self.check("Specialised Killstreak Brass Beast", 2, None, "Brass Beast", "Specialized Killstreak Brass Beast")
        self.check("ks scattergun", 1, None, "Scattergun", "Killstreak Scattergun")

    def test_quality_and_extras_are_ordered_like_price_lists(self):
        self.check("Strange Specialized Killstreak Australium Rocket Launcher", 2, "Strange", "Rocket Launcher",
                   "Strange Specialized Killstreak Australium Rocket Launcher")
        self.check("festivized professional killstreak scattergun", 3, None, "Scattergun",
                   "Festivized Professional Killstreak Scattergun")
        self.check("Non-Craftable Strange pks Black Box", 3, "Strange", "Black Box",
                   "Non-Craftable Strange Professional Killstreak Black Box")
        self.check("Collector's Specialized Killstreak Brass Beast", 2, "Collector's", "Brass Beast",
                   "Collector's Specialized Killstreak Brass Beast")

    def test_plain_names_stay_untouched(self):
        self.check("Rocket Launcher", None, None, "Rocket Launcher", "Rocket Launcher")
        self.check("Pro Pistol", None, None, "Pro Pistol", "Pro Pistol")  # a lone "pro" is no tier
        self.check("Festive Axtinguisher", None, None, "Festive Axtinguisher", "Festive Axtinguisher")

    def test_selected_tier_is_used_when_the_text_has_none(self):
        self.assertEqual(compose_search(parse_search("Brass Beast", 3)), "Professional Killstreak Brass Beast")
        self.assertEqual(parse_search("pro ks Brass Beast", 2)["tier"], 3)  # the text wins

    def test_tier_in_item_names_and_screenshot_lines(self):
        self.assertEqual(killstreak_tier("Strange Professional Killstreak Rocket Launcher"), 3)
        self.assertEqual(killstreak_tier("Specialized Killstreak Brass Beast"), 2)
        self.assertEqual(killstreak_tier("Killstreak Scattergun"), 1)
        self.assertIsNone(killstreak_tier("Killstreaker: Hypno-Beam"))
        self.assertIsNone(killstreak_tier("Killstreaks Active"))
        self.assertEqual(infer_killstreak(["Sheen: Team Shine", "Specialized Killstreak Brass Beast"]), 2)
        self.assertIsNone(infer_killstreak(["Rocket Launcher"]))


def row(name, sku):
    return {"name": name, "sku": sku}


class SearchVariantTests(unittest.TestCase):
    @patch("market.search_items")
    def test_query_is_rebuilt_in_price_list_order(self, search):
        search.return_value = [row("Professional Killstreak Rocket Launcher", "205;6;kt-3")]
        result = search_variants("pro ks rocket launcher")
        self.assertEqual(search.call_args_list[0].args[0], "Professional Killstreak Rocket Launcher")
        self.assertEqual(result[0]["sku"], "205;6;kt-3")
        for call in search.call_args_list:
            self.assertNotEqual(call.args[0], "pro ks rocket launcher")  # raw text only as a last resort

    @patch("market.search_items")
    def test_plain_weapon_name_also_searches_its_killstreak_versions(self, search):
        search.side_effect = lambda q: {"Rocket Launcher": [row("Alien Tech Rocket Launcher (Factory New)", "205;15;pk1")],
                                        "Killstreak Rocket Launcher": [row("Professional Killstreak Rocket Launcher", "205;6;kt-3")]}.get(q, [])
        names = [r["name"] for r in search_variants("Rocket Launcher")]
        self.assertEqual(names[0], "Professional Killstreak Rocket Launcher")  # the weapon before the skin
        self.assertIn("Alien Tech Rocket Launcher (Factory New)", names)

    @patch("market.search_items")
    def test_exact_name_first_and_kits_last(self, search):
        search.return_value = [row("Professional Killstreak Rocket Launcher Kit", "6526;6;kt-3;td-205"),
                               row("Festivized Professional Killstreak Rocket Launcher", "205;6;kt-3;festive"),
                               row("Professional Killstreak Rocket Launcher", "205;6;kt-3")]
        names = [r["name"] for r in search_variants("Professional Killstreak Rocket Launcher")]
        self.assertEqual(names, ["Professional Killstreak Rocket Launcher", "Festivized Professional Killstreak Rocket Launcher",
                                 "Professional Killstreak Rocket Launcher Kit"])
        kits = [r["name"] for r in search_variants("pro ks rocket launcher kit")]
        self.assertEqual(kits[0], "Professional Killstreak Rocket Launcher Kit")  # asked for the kit: it comes first

    @patch("market.search_items")
    def test_typed_text_is_the_last_resort_and_errors_surface(self, search):
        search.side_effect = lambda q: [row("Odd Name", "1;6")] if q == "odd name" else []
        self.assertEqual([r["name"] for r in search_variants("odd name")], ["Odd Name"])
        search.side_effect = MarketError("down")
        with self.assertRaises(MarketError):
            search_variants("pro ks rocket launcher")

    @patch("market.search_items", return_value=[])
    def test_nothing_found_is_an_empty_list(self, search):
        self.assertEqual(search_variants("pro ks nothing"), [])


def desc(name, quality, lines, classid="1"):
    return {"classid": classid, "instanceid": "0", "tradable": 1, "market_hash_name": name,
            "tags": [{"category": "Quality", "internal_name": quality}],
            "descriptions": [{"value": line} for line in lines]}


class InventoryKillstreakTests(unittest.TestCase):
    def parse(self, d, records):
        return parse_inventory(ID, [{"assetid": "1", "classid": "1"}], {("1", "0"): d}, records).items[0]

    def test_killstreak_weapon_with_sheen_and_killstreaker_is_checkable(self):
        item = self.parse(desc("Professional Killstreak Rocket Launcher", "Unique",
                               ["Killstreaker: Hypno-Beam", "Sheen: Team Shine"]),
                          [{"name": "Professional Killstreak Rocket Launcher", "sku": "205;6;kt-3"}])
        self.assertEqual(item.sku, "205;6;kt-3")
        self.assertEqual(item.reason, "")  # sheen and killstreaker do not block the price check
        self.assertEqual(len(item.notes), 2)  # but stay visible

    def test_paint_or_spell_on_a_killstreak_weapon_still_needs_a_manual_check(self):
        item = self.parse(desc("Specialized Killstreak Brass Beast", "Unique", ["Sheen: Team Shine", "Paint Color: Pink as Hell"]),
                          [{"name": "Specialized Killstreak Brass Beast", "sku": "312;6;kt-2"}])
        self.assertTrue(item.reason)
        item = self.parse(desc("Specialized Killstreak Brass Beast", "Unique", ["Halloween: Voices From Below (spell)"]),
                          [{"name": "Specialized Killstreak Brass Beast", "sku": "312;6;kt-2"}])
        self.assertTrue(item.reason)

    @patch("steam_inventory.resolve_variant")
    def test_the_tier_must_match_the_resolved_variant(self, resolve):
        resolve.return_value = {"name": "Professional Killstreak Rocket Launcher", "sku": "205;6;kt-2"}
        item = self.parse(desc("Professional Killstreak Rocket Launcher", "Unique", ["Sheen: Team Shine"]),
                          [{"name": "Professional Killstreak Rocket Launcher", "sku": "205;6;kt-2"}])
        self.assertIsNone(item.sku)

    def test_kit_fabricator_sheen_in_brackets_does_not_block_the_check(self):
        name = "Specialized Killstreak Loose Cannon Kit Fabricator"
        sku = "20002;6;kt-2;td-996;od-6523;oq-6"
        item = self.parse(desc(name, "Unique", ["(Sheen: Agonizing Emerald)"]), [{"name": name, "sku": sku}])
        self.assertEqual((item.sku, item.reason), (sku, ""))

    def test_case_listing_possible_effects_is_not_an_unusual(self):
        # Steam lists every effect a case can contain; the case itself is a plain Unique item.
        lines = ["Contains a community made item from the Winter 2022 Cosmetic Collection.",
                 "★ Unusual Effect: Green Confetti", "★ Unusual Effect: Purple Confetti",
                 "★ Unusual Effect: Haunted Ghosts"]
        name = "Winter 2022 Cosmetic Case"
        item = self.parse(desc(name, "Unique", lines), [{"name": name, "sku": "5947;6;c139"}])
        self.assertEqual((item.sku, item.reason), ("5947;6;c139", ""))

    def test_a_single_effect_on_a_non_unusual_item_still_stops(self):
        item = self.parse(desc("Team Captain", "Unique", ["★ Unusual Effect: Burning Flames"]),
                          [{"name": "Team Captain", "sku": "378;6"}])
        self.assertIsNone(item.sku)

    def test_strange_killstreak_weapon_keeps_its_quality(self):
        item = self.parse(desc("Strange Professional Killstreak Rocket Launcher", "Strange", ["Sheen: Fire Horns"]),
                          [{"name": "Strange Professional Killstreak Rocket Launcher", "sku": "205;11;kt-3"}])
        self.assertEqual((item.sku, item.reason), ("205;11;kt-3", ""))


class CategoryTests(unittest.TestCase):
    def test_weapon_tier_ignores_kits_and_fabricators(self):
        self.assertEqual(weapon_tier("205;6;kt-3"), 3)
        self.assertEqual(weapon_tier("205;11;kt-2;festive"), 2)
        self.assertEqual(weapon_tier("200;5;kt-1;u703"), 1)  # unusual killstreak weapon
        self.assertIsNone(weapon_tier("6526;6;kt-3;td-205"))
        self.assertIsNone(weapon_tier("20002;6;kt-3;td-205;od-6523;oq-6"))
        self.assertIsNone(weapon_tier("205;6"))

    def test_categories(self):
        self.assertIn("Killstreak-Waffen", CATEGORIES)
        self.assertTrue(in_category("205;6;kt-3", "Killstreak-Waffen"))
        self.assertTrue(in_category("205;6;kt-3", "Professional Killstreak"))
        self.assertFalse(in_category("205;6;kt-2", "Professional Killstreak"))
        self.assertTrue(in_category("205;6;kt-2", "Specialized Killstreak"))
        self.assertTrue(in_category("205;6;kt-1", "Killstreak (Basis)"))
        self.assertFalse(in_category("205;6", "Killstreak-Waffen"))
        self.assertTrue(in_category("200;5;kt-1;u703", "Unusuals"))
        self.assertTrue(in_category("205;6;kt-3", "Andere Items"))
        self.assertTrue(in_category("205;6", "Alle Kategorien"))

    def test_scans_can_be_limited_to_one_killstreak_tier(self):
        def rec(sku, name):
            return {"sku": sku, "name": name, "buy": {"keys": 0, "metal": 20}, "sell": {"keys": 0, "metal": 30}, "time": NOW - 3600}
        rows = [rec("205;6;kt-3", "Pro"), rec("205;6;kt-2", "Spec"), rec("205;6", "Plain"), rec("6526;6;kt-3;td-205", "Pro Kit")]
        pool = full_pool(rows, "Professional Killstreak", Decimal(900), 675, Decimal(9), now=NOW)
        self.assertEqual([r["sku"] for r in pool], ["205;6;kt-3"])
        pool = full_pool(rows, "Killstreak-Waffen", Decimal(900), 675, Decimal(9), now=NOW)
        self.assertEqual({r["sku"] for r in pool}, {"205;6;kt-3", "205;6;kt-2"})
        quick = candidate_items(rows, "Specialized Killstreak", Decimal(900), 675)
        self.assertEqual([r["sku"] for r in quick], ["205;6;kt-2"])


class SourceHonestyTests(unittest.TestCase):
    def test_stn_item_not_found_is_reported_as_not_listed(self):
        html = "<html><body>Item not found! Keys Items Hats</body></html>"
        with self.assertRaises(NotListed):
            parse_stn(html, "Professional Killstreak Rocket Launcher", "205;6;kt-3", "https://stntrading.eu/x")

    @patch("marketplaces.market_html")
    def test_crate_404_is_not_listed_other_errors_stay_errors(self, page):
        err = MarketError("crate.tf: Quelle nicht erreichbar")
        err.status = 404
        page.side_effect = err
        with self.assertRaises(NotListed):
            crate_listings("Professional Killstreak Rocket Launcher", "205;6;kt-3")
        err500 = MarketError("down")
        err500.status = 500
        page.side_effect = err500
        with self.assertRaises(MarketError) as caught:
            crate_listings("Professional Killstreak Rocket Launcher", "205;6;kt-3")
        self.assertNotIsInstance(caught.exception, NotListed)

    @patch("marketplaces.crate_listings", side_effect=NotListed("nicht gelistet"))
    @patch("marketplaces.stn_listings", side_effect=NotListed("nicht gelistet"))
    @patch("marketplaces.scrap_listings", return_value=[])
    @patch("market.everyday_listings", return_value=[])
    def test_not_listed_is_its_own_state_and_no_error(self, everyday, scrap, stn, crate):
        offers, errors, reports = collect_listings("Professional Killstreak Rocket Launcher", "205;6;kt-3")
        self.assertEqual(errors, [])
        states = {r.source: r.state for r in reports}
        self.assertEqual(states["Crate.tf"], "Nicht gelistet")
        self.assertEqual(states["STN.Trading"], "Nicht gelistet")

    @patch("market.get")
    def test_everyday_empty_page_is_a_failure_not_zero_offers(self, get):
        import market
        market._everyday_pages.clear()
        get.return_value.text = ""
        with self.assertRaises(MarketError) as caught:
            market.everyday_listings("Professional Killstreak Rocket Launcher")
        self.assertIn("leere Seite", str(caught.exception))
        market._everyday_pages["professional killstreak rocket launcher"] = "https://everyday.tf/item/78722"
        try:
            with self.assertRaises(MarketError):
                market.everyday_listings("Professional Killstreak Rocket Launcher")
        finally:
            market._everyday_pages.clear()


class SearchFormTests(unittest.TestCase):
    def app(self):
        return AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()

    @patch("market.collect_listings", return_value=([], [], []))
    @patch("market.reference_price", return_value={"buy": {"keys": 0, "metal": 50}, "sell": {"keys": 0, "metal": 61.11}, "time": 1796000000})
    @patch("market.search_items")
    def test_tier_selection_and_typed_aliases_find_killstreak_weapons(self, search, price, offers):
        search.side_effect = lambda q: ([row("Professional Killstreak Brass Beast", "312;6;kt-3")]
                                        if q == "Professional Killstreak Brass Beast" else [])
        app = self.app()
        app.text_input(key="search_query").set_value("brass beast")
        app.selectbox(key="search_tier").set_value("Professional Killstreak")
        next(b for b in app.button if b.label == "Item suchen").click().run()
        self.assertFalse(app.exception)
        self.assertEqual([r["sku"] for r in app.session_state["results"]], ["312;6;kt-3"])
        app = self.app()
        app.text_input(key="search_query").set_value("pro ks brass beast")
        next(b for b in app.button if b.label == "Item suchen").click().run()
        self.assertEqual([r["sku"] for r in app.session_state["results"]], ["312;6;kt-3"])


if __name__ == "__main__":
    unittest.main()
