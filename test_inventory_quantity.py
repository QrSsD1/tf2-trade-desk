import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import inventory_list as il
from inventory_sales import SaleFilters, allocate_bids, evaluate_sale
from market import Listing
from steam_inventory import InventoryItem

ID = '76561199100000000'
KEY_NAME = 'Mann Co. Supply Crate Key'
KEY_SKU = '5021;6'
RATE = 675


def stack(qty, name=KEY_NAME, sku=KEY_SKU):
    return InventoryItem(name, sku, tuple(str(100 + i) for i in range(qty)), qty)


def bid(price, stock, seller='B', source='STN.Trading'):
    return Listing('buy', {'keys': 0, 'metal': price}, seller, source, f'https://example.invalid/{seller}', stock=stock)


class LogicTests(unittest.TestCase):
    def state(self, **values):
        return patch.object(il.st, 'session_state', {'inv_qty': values})

    def test_chosen_quantity_is_clamped_to_what_is_owned(self):
        item = stack(7)
        key = il.item_key(item)
        with self.state():
            self.assertEqual(il.chosen_quantity(item), 1)            # nothing chosen: one piece
        with self.state(**{key: 5}):
            self.assertEqual(il.chosen_quantity(item), 5)
        for value in (0, -3, 'x', None):
            with self.state(**{key: value}):
                self.assertEqual(il.chosen_quantity(item), 1, value)
        with self.state(**{key: 99}):
            self.assertEqual(il.chosen_quantity(item), 7)            # never more than owned

    def test_with_quantity_keeps_only_the_chosen_pieces_and_their_asset_ids(self):
        item = stack(7)
        with self.state(**{il.item_key(item): 3}):
            (part,) = il.with_quantity([item])
        self.assertEqual((part.quantity, part.asset_ids), (3, ('100', '101', '102')))
        self.assertEqual(item.quantity, 7)  # the inventory itself is not changed

    def test_greedy_split_over_buyers(self):
        bids = [bid(20, 3, 'A'), bid(18, 5, 'B'), bid(10, 9, 'C')]
        lines, left = allocate_bids(bids, 7)
        self.assertEqual([(o.seller, n) for o, n in lines], [('A', 3), ('B', 4)])
        self.assertEqual(left, 0)
        lines, left = allocate_bids(bids[:1], 7)
        self.assertEqual(([(o.seller, n) for o, n in lines], left), ([('A', 3)], 4))  # 4 pieces have no buyer
        lines, left = allocate_bids([bid(5, None, 'N')], 2)
        self.assertEqual(([n for _, n in lines], left), ([1], 1))                    # unknown capacity counts one piece
        self.assertEqual(allocate_bids([], 3), ([], 3))
        self.assertEqual(allocate_bids(bids, 0), ([], 0))

    def test_every_valid_bid_is_kept_highest_first(self):
        offers = [bid(10, 2, 'C'), bid(20, 3, 'A'), bid(15, 1, 'B'), Listing('sell', {'metal': 1}, 'S', 'x', 'u', stock=1)]
        result = evaluate_sale(stack(7), offers, None, RATE, SaleFilters())
        self.assertEqual([o.seller for o in result.bids], ['A', 'B', 'C'])
        self.assertEqual(result.offer.seller, 'A')

    def test_total_splits_a_stack_over_the_buyers(self):
        item = stack(7)
        result = evaluate_sale(item, [bid(20, 3, 'A'), bid(18, 5, 'B')], None, RATE, SaleFilters())
        self.assertEqual(il.sale_total([result], RATE), Decimal(20 * 9 * 3 + 18 * 9 * 4))


CATALOG = [{'name': KEY_NAME, 'sku': KEY_SKU, 'buy': {'metal': 73}, 'sell': {'metal': 75}, 'time': time.time()}]
KEY_RATE = {'buy': {'metal': 73}, 'sell': {'metal': 75}}


def seven_keys():
    desc = {'classid': '1', 'instanceid': '0', 'tradable': 1, 'market_hash_name': KEY_NAME,
            'tags': [{'category': 'Quality', 'internal_name': 'Unique'}], 'descriptions': []}
    assets = [{'assetid': str(200 + i), 'classid': '1', 'amount': '1'} for i in range(7)]
    return assets, {('1', '0'): desc}


class ViewTests(unittest.TestCase):
    def setUp(self):
        patches = [patch('inventory_view.reference_catalog', return_value=CATALOG),
                   patch('inventory_view.load_inventory_pages', return_value=seven_keys()),
                   patch('inventory_view.reference_price', return_value=KEY_RATE),
                   patch('market.reference_price', return_value=KEY_RATE),
                   patch('market.collect_listings', return_value=([], [], [])),
                   patch('inventory_grid.schema_icons', return_value={}),
                   patch('inventory_sales.collect_listings')]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.collect = mocks[-1]
        self.collect.return_value = ([bid(20, 3, 'Anna'), bid(18, 5, 'Ben')], [], [])

    def open(self):
        app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        app.text_input(key='inventory_profile').set_value(ID).run()
        next(b for b in app.button if b.label == 'TF2-Inventar einlesen').click().run()
        self.assertFalse(app.exception)
        app.segmented_control(key='inv_view').set_value('Tabelle').run()
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        self.assertFalse(app.exception)
        return app

    def quantity_box(self, app):
        return next(n for n in app.number_input if n.label == f'Stückzahl {KEY_NAME}')

    def summary(self, app):
        return next(m.value for m in app.markdown if 'Stück gewählt' in m.value)

    def test_the_stack_is_listed_with_one_piece_chosen_and_a_max_button(self):
        app = self.open()
        box = self.quantity_box(app)
        self.assertEqual((box.value, box.min, box.max), (1, 1, 7))
        self.assertIn('1 von 7 Stück gewählt', self.summary(app))
        self.assertTrue(any(b.label == 'Max' and not b.disabled for b in app.button))

    def test_max_takes_every_piece_and_the_number_box_can_go_back(self):
        app = self.open()
        next(b for b in app.button if b.label == 'Max').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.quantity_box(app).value, 7)
        self.assertIn('7 von 7 Stück gewählt', self.summary(app))
        self.quantity_box(app).set_value(4).run()
        self.assertEqual(self.quantity_box(app).value, 4)
        self.assertIn('4 von 7 Stück gewählt', self.summary(app))
        next(b for b in app.button if b.label == 'Alle auf Max').click().run()
        self.assertEqual(self.quantity_box(app).value, 7)
        next(b for b in app.button if b.label == 'Alle auf 1').click().run()
        self.assertEqual(self.quantity_box(app).value, 1)

    def test_the_sale_check_uses_the_chosen_amount_and_splits_it_over_buyers(self):
        app = self.open()
        next(b for b in app.button if b.label == 'Max').click().run()
        next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen')).click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any('Auswahl (1 Varianten, 7 Stück)' in c.value for c in app.caption))
        # the card starts with the chosen 7, has its own Max button, and shows the split 3 + 4
        card_box = next(n for n in app.number_input if n.label == 'Stückzahl verkaufen')
        self.assertEqual((card_box.value, card_box.max), (7, 7))
        self.assertTrue(any('verteilt auf 2 Käufer' in m.value for m in app.markdown))
        self.assertTrue(any('Erlös für 7 von 7 Stück' in m.value for m in app.markdown))
        self.assertTrue(any(e.label.startswith('So verteilst du 7 Stück auf 2 Käufer') for e in app.expander))
        total = next(m for m in app.metric if m.label == 'Erlös der gewählten Mengen')
        self.assertTrue(total.value.startswith('≈'))
        # one buyer takes less than asked: smaller amount, no split
        for box in [n for n in app.number_input if n.label == 'Stückzahl verkaufen']:  # the work-list card and the list card
            box.set_value(2)
        app.run()
        self.assertFalse(any('verteilt auf' in m.value for m in app.markdown))
        self.assertTrue(any('Erlös für 2 von 2 Stück' in m.value for m in app.markdown))

    def test_stock_without_any_buyer_capacity_is_reported_not_hidden(self):
        self.collect.return_value = ([bid(20, 3, 'Anna')], [], [])
        app = self.open()
        next(b for b in app.button if b.label == 'Max').click().run()
        next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen')).click().run()
        self.assertTrue(any('Für 4 Stück gibt es keine bestätigten Gebote' in w.value for w in app.warning))
        self.assertTrue(any('Erlös für 3 von 7 Stück' in m.value for m in app.markdown))

    def test_the_comparison_opens_with_the_chosen_amount_and_a_max_button(self):
        app = self.open()
        self.quantity_box(app).set_value(3).run()
        next(b for b in app.button if b.label == 'Preise vergleichen').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['desk_mode'], 'Preisvergleich')
        self.assertEqual(next(n for n in app.number_input if n.label == 'Anzahl').value, 3)
        next(b for b in app.button if b.label == 'Max (7)').click().run()
        self.assertEqual(next(n for n in app.number_input if n.label == 'Anzahl').value, 7)

    def test_a_single_piece_has_no_max_button(self):
        with patch('inventory_view.load_inventory_pages', return_value=(seven_keys()[0][:1], seven_keys()[1])):
            app = self.open()
        self.assertTrue(all(b.disabled for b in app.button if b.label == 'Max'))


if __name__ == '__main__':
    unittest.main()
