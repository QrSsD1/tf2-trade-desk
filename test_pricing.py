import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest

from demo_data import DEMO_SCRAP_PER_KEY, GREEN_ENERGY, OFFERS, SAPPED, SOURCE_A, SOURCE_B
from pricing import SCRAP_PER_REF, Offer, Side, compare_offers, format_price


class CompareOffersTests(unittest.TestCase):
    def test_selects_lowest_ask_and_highest_bid_in_scrap(self):
        offers = (
            Offer(SAPPED, Side.SELL, SOURCE_A, 10, 65 * SCRAP_PER_REF),
            Offer(SAPPED, Side.SELL, SOURCE_B, 11, 2 * SCRAP_PER_REF),
            Offer(SAPPED, Side.BUY, SOURCE_B, 10, 55 * SCRAP_PER_REF),
            Offer(SAPPED, Side.BUY, SOURCE_A, 9, 118 * SCRAP_PER_REF),
        )
        result = compare_offers(SAPPED, offers, DEMO_SCRAP_PER_KEY)

        self.assertEqual(result.best_sell_offer, offers[1])
        self.assertEqual(result.best_buy_offer, offers[3])

    def test_excludes_cheaper_ask_and_higher_bid_for_another_effect(self):
        high_bid_for_other_effect = Offer(GREEN_ENERGY, Side.BUY, SOURCE_A, 99, 0)
        result = compare_offers(
            SAPPED, (*OFFERS, high_bid_for_other_effect), DEMO_SCRAP_PER_KEY
        )

        self.assertEqual(result.best_sell_offer, OFFERS[2])
        self.assertEqual(result.best_buy_offer, OFFERS[3])

    def test_omits_estimate_when_either_side_is_missing(self):
        for side in Side:
            with self.subTest(side=side):
                offers = (offer for offer in OFFERS if offer.side is side)
                result = compare_offers(SAPPED, offers, DEMO_SCRAP_PER_KEY)
                remaining_offer = (
                    result.best_sell_offer if side is Side.SELL else result.best_buy_offer
                )
                self.assertIsNotNone(remaining_offer)
                self.assertIsNone(result.estimated_scrap)

    def test_rounds_half_scrap_up_and_formats_tf2_units(self):
        result = compare_offers(SAPPED, OFFERS, DEMO_SCRAP_PER_KEY)

        self.assertEqual(result.estimated_scrap, 5684)
        self.assertEqual(format_price(5684, DEMO_SCRAP_PER_KEY), "10 Keys + 31,55 Ref")
        self.assertEqual(
            format_price(DEMO_SCRAP_PER_KEY + 1, DEMO_SCRAP_PER_KEY), "1 Key + 0,11 Ref"
        )
