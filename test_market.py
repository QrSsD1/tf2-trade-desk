import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from decimal import Decimal
from unittest.mock import patch
from market import metal_to_scrap, price_text, multiply_price, parse_everyday, search_items
from recognition import text_candidates
from localization import infer_traits, effects, canonical_effect


class MarketTests(unittest.TestCase):
    def test_tf2_ninths_and_quantity_do_not_accumulate_decimal_error(self):
        self.assertEqual(metal_to_scrap(35.33), 318)
        self.assertEqual(price_text(multiply_price({"metal": .66},1000)), "666,66 Ref")
        self.assertEqual(price_text({"keys":1,"metal":.11}), "1 Key + 0,11 Ref")

    def test_streamed_html_excludes_other_variants_and_has_real_sides(self):
        def row(name,side,identifier):
            return f'''<section aria-label="{side} 3 for 35.33 ref each"><img alt="{name}">
            <a href="/inventory/76561190000000001">Bot</a><form action="/checkout/sell/76561190000000001/{identifier}"></form>
            <button commandfor="listing-{identifier}"></button></section>'''
        html = "<template>"+row("Non-Craftable Tour of Duty Ticket","Selling",1)+row("Tour of Duty Ticket","Selling",2)+row("Non-Craftable Tour of Duty Ticket","Buying",3)+"</template>"
        offers = parse_everyday(html,"Non-Craftable Tour of Duty Ticket","https://everyday.tf/item/131")
        self.assertEqual([o.side for o in offers],["sell","buy"])
        self.assertEqual(offers[0].stock,3)
        self.assertEqual(offers[0].price["metal"],35.33)

    def test_ocr_does_not_match_ui_label_to_anger(self):
        items = [{"item_name":"Anger"},{"item_name":"Tour of Duty Ticket"}]
        self.assertEqual(text_candidates(["Angebot andern"],items),[])
        self.assertEqual(text_candidates(["Non-Craftable Tour of Duty Ticket"],items),["Tour of Duty Ticket"])

    def test_wrapped_german_item_name_and_quality(self):
        lines = ["Schädelspaltende", "Kopfschmerzen -", "Ungewohnlich"]
        self.assertEqual(text_candidates(lines,[{"item_name":"Splitting Headache"}]),["Splitting Headache"])
        self.assertEqual(infer_traits(lines),{"quality":5,"effect":None})

    def test_effect_can_be_read_in_both_languages(self):
        self.assertEqual(infer_traits(["Ungewöhnlicher Effekt: Brennende Flammen"]),{"quality":5,"effect":13})
        self.assertEqual(infer_traits(["Unusual Effect: Burning Flames"]),{"quality":5,"effect":13})

    def test_sapped_duplicate_particle_id_uses_market_identity(self):
        self.assertEqual(infer_traits(["Ungewohnlich", "Ungewöhnlicher Effekt: Sabotiert"]),{"quality":5,"effect":295})
        self.assertEqual(canonical_effect(296),295)
        self.assertEqual([x['id'] for x in effects() if x['name']=='Sapped'],[295])

    def test_unusual_overlay_and_single_item_offer_are_parsed(self):
        html = '''<section aria-label="Selling 1 for 9 keys 30.00 ref">
        <img alt="" src="Sapped.avif"><img alt="Sapped Splitting Headache">
        <a href="/inventory/76561190000000001">Bot</a>
        <form action="/checkout/sell/76561190000000001/123"></form></section>'''
        found = parse_everyday(html,'Sapped Splitting Headache','https://everyday.tf/item/101388')
        self.assertEqual(len(found),1)
        self.assertEqual(found[0].price,{'keys':9.0,'metal':30.0})

    @patch("market.get")
    def test_search_uses_supported_page_size(self, get):
        get.return_value.json.return_value = {"data":{"results":[]}}
        search_items("Ticket")
        self.assertLessEqual(get.call_args.kwargs["params"]["limit"],50)


if __name__ == "__main__":
    unittest.main()


class OfferSanityTests(unittest.TestCase):
    def test_key_is_never_priced_in_keys(self):
        from market import Listing, plausible_offers
        real = Listing("sell", {"keys": 0, "metal": 75}, "a", "everyday.tf", "u")
        bogus = Listing("sell", {"keys": 20, "metal": 0}, "b", "everyday.tf", "u")
        self.assertEqual(plausible_offers("5021;6", [real, bogus]), ([real], 1))
        # Normal items may legitimately cost keys.
        self.assertEqual(plausible_offers("31390;5;u295", [bogus]), ([bogus], 0))

    def test_site_placeholder_capacity_is_not_confirmed_stock(self):
        row = '''<section aria-label="Buying 65535 for 74.88 ref each"><img alt="Mann Co. Supply Crate Key">
        <a href="/inventory/76561190000000001">Bot</a><form action="/checkout/sell/76561190000000001/1"></form></section>'''
        offers = parse_everyday("<template>"+row+"</template>", "Mann Co. Supply Crate Key", "https://everyday.tf/item/4")
        self.assertEqual(len(offers), 1)
        self.assertIsNone(offers[0].stock)
        self.assertIn("65535", offers[0].details)
