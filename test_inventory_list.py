import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import inventory_list as il
from market import Listing
from steam_inventory import InventoryItem

ID = '76561199100000000'


def item(name, sku, qty=1, tradable=True, reason='', notes=(), ids=('1',)):
    return InventoryItem(name, sku, tuple(ids), qty, tuple(notes), reason, tradable)


TICKET = item('Non-Craftable Tour of Duty Ticket', '725;6;uncraftable', 2, ids=('10', '11'))
KS = item('Strange Professional Killstreak Rocket Launcher', '205;11;kt-3', 1, notes=('Sheen: Team Shine',), ids=('20',))
KEY = item('Mann Co. Supply Crate Key', None, 3, tradable=False, reason='Nicht handelbar', ids=('30',))
PAINTED = item('Vintage Team Captain', '378;3', 1, reason='Zusatzmerkmale: Preis und Annahme manuell prüfen',
               notes=('Paint Color: Pink as Hell',), ids=('40',))
UNUSUAL = item('Sapped Splitting Headache', '31390;5;u295', 1, ids=('50',))
ITEMS = (TICKET, KS, KEY, PAINTED, UNUSUAL)


class LogicTests(unittest.TestCase):
    def test_key_is_unique_per_row_even_for_the_same_sku(self):
        a = item('X', '205;6;kt-3', ids=('1',))
        b = item('X', '205;6;kt-3', ids=('2',))
        self.assertNotEqual(il.item_key(a), il.item_key(b))
        self.assertEqual(il.item_key(item('Unknown', None, ids=())), 'Unknown_')

    def test_status_and_comparable(self):
        self.assertEqual(il.item_status(TICKET), 'Handelbar')
        self.assertIn('Sheen', il.item_status(KS))
        self.assertEqual(il.item_status(KEY), 'Nicht handelbar')
        self.assertEqual(il.item_status(PAINTED), 'Manuell prüfen')
        self.assertTrue(il.item_status(item('Y', None, reason='Effekt unklar')).startswith('Nicht zugeordnet'))
        self.assertEqual([il.comparable(i) for i in ITEMS], [True, True, False, False, True])

    def test_search_and_kind_filters(self):
        names = lambda **kw: [i.name for i in ITEMS if il.matches(i, **kw)]
        self.assertEqual(len(names()), 5)
        self.assertEqual(names(text='ticket'), [TICKET.name])
        self.assertEqual(names(text='kt-3'), [KS.name])            # SKU is searched too
        self.assertEqual(names(text='team shine'), [KS.name])      # and the extras
        self.assertEqual(names(kind='Nicht handelbar'), [KEY.name])
        self.assertEqual(names(kind='Unusuals'), [UNUSUAL.name])
        self.assertEqual(names(kind='Killstreak-Waffen'), [KS.name])
        self.assertEqual(names(kind='Manuell prüfen'), [PAINTED.name])
        self.assertNotIn(KEY.name, names(kind='Handelbar'))
        self.assertEqual(names(text='ticket', kind='Unusuals'), [])

    def test_table_has_every_row_with_values_in_ref(self):
        values = {'725;6;uncraftable': Decimal(315), '205;11;kt-3': Decimal(90)}
        table = il.frame(ITEMS, {il.item_key(TICKET)}, values)
        self.assertEqual(len(table), 5)
        self.assertEqual(table['Auswählen'].tolist(), [True, False, False, False, False])
        self.assertEqual(table.loc[0, 'Marktwert pro Stück (Ref)'], 35.0)      # 315 scrap
        self.assertEqual(table.loc[0, 'Gesamtwert (Ref)'], 70.0)               # two pieces
        self.assertTrue(table['Marktwert pro Stück (Ref)'].isna()[2])          # no estimate for the blocked key
        self.assertEqual(table.loc[2, 'Status'], 'Nicht handelbar')

    def test_value_counts_only_tradable_items_and_reports_unpriced_pieces(self):
        values = {'725;6;uncraftable': Decimal(315)}
        total, unpriced = il.total_value(ITEMS, values)
        self.assertEqual(total, Decimal(630))
        self.assertEqual(unpriced, 3)  # killstreak weapon, painted hat, unusual: tradable, no estimate; the key is blocked

    def test_selection_keeps_choices_hidden_by_a_filter(self):
        self.assertEqual(il.sync_selection({'a', 'b'}, ['b', 'c'], {'c'}), {'a', 'c'})
        self.assertEqual(il.sync_selection(set(), ['a'], {'a'}), {'a'})
        self.assertEqual(il.sync_selection({'a'}, ['a'], set()), set())

    def test_sale_total_uses_best_bid_times_confirmed_quantity(self):
        class R:
            def __init__(self, offer, qty):
                self.offer, self.max_quantity = offer, qty
        bid = Listing('buy', {'keys': 0, 'metal': 15}, 'B', 'STN.Trading', 'u', stock=2)
        self.assertEqual(il.sale_total([R(bid, 2), R(None, 0), R(bid, 0)], 675), Decimal(270))


def pasted_inventory():
    def desc(classid, name, quality, lines=(), tradable=1):
        return {'classid': classid, 'instanceid': '0', 'tradable': tradable, 'market_hash_name': name,
                'tags': [{'category': 'Quality', 'internal_name': quality}],
                'descriptions': [{'value': line} for line in lines]}
    descriptions = {('1', '0'): desc('1', 'Tour of Duty Ticket', 'Unique', ['( Not Usable in Crafting )']),
                    ('2', '0'): desc('2', 'Strange Professional Killstreak Rocket Launcher', 'Strange', ['Sheen: Team Shine']),
                    ('3', '0'): desc('3', 'Mann Co. Supply Crate Key', 'Unique', tradable=0)}
    assets = [{'assetid': '10', 'classid': '1', 'amount': '1'}, {'assetid': '11', 'classid': '1', 'amount': '1'},
              {'assetid': '20', 'classid': '2', 'amount': '1'}, {'assetid': '30', 'classid': '3', 'amount': '1'}]
    return assets, descriptions


CATALOG = [{'name': 'Non-Craftable Tour of Duty Ticket', 'sku': '725;6;uncraftable', 'buy': {'metal': 9}, 'sell': {'metal': 11}, 'time': time.time()},
           {'name': 'Strange Professional Killstreak Rocket Launcher', 'sku': '205;11;kt-3', 'buy': {'keys': 1, 'metal': 5}, 'sell': {'keys': 1, 'metal': 9}, 'time': time.time()}]
KEY_RATE = {'buy': {'metal': 73}, 'sell': {'metal': 75}}


class ListViewTests(unittest.TestCase):
    def open(self, view='Tabelle'):
        app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        app.text_input(key='inventory_profile').set_value(ID).run()
        next(b for b in app.button if b.label == 'TF2-Inventar einlesen').click().run()
        self.assertFalse(app.exception)
        if view == 'Tabelle':
            app.segmented_control(key='inv_view').set_value('Tabelle').run()
            self.assertFalse(app.exception)
        return app

    def setUp(self):
        patches = [patch('inventory_view.reference_catalog', return_value=CATALOG),
                   patch('inventory_view.load_inventory_pages', return_value=pasted_inventory()),
                   patch('inventory_view.reference_price', return_value=KEY_RATE),
                   patch('market.reference_price', return_value=KEY_RATE),
                   patch('inventory_sales.collect_listings'),
                   patch('market.collect_listings', return_value=([], [], [])),
                   patch('inventory_grid.schema_icons', return_value={'725': 'https://media.steampowered.com/apps/440/icons/mvm_ticket.abc.png'})]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.collect = mocks[4]
        self.collect.return_value = ([Listing('buy', {'metal': 15}, 'Buyer', 'STN.Trading', 'https://stntrading.eu/x', stock=2)], [], [])

    def rows(self, app):
        return app.data_editor[0].value

    def test_every_item_is_listed_including_the_blocked_one_with_a_value_estimate(self):
        app = self.open()
        table = self.rows(app)
        self.assertEqual(sorted(table['Item']), sorted([
            'Non-Craftable Tour of Duty Ticket', 'Strange Professional Killstreak Rocket Launcher', 'Mann Co. Supply Crate Key']))
        status = dict(zip(table['Item'], table['Status']))
        self.assertEqual(status['Mann Co. Supply Crate Key'], 'Nicht handelbar')
        self.assertIn('Sheen', status['Strange Professional Killstreak Rocket Launcher'])
        value = dict(zip(table['Item'], table['Marktwert pro Stück (Ref)']))
        self.assertEqual(value['Non-Craftable Tour of Duty Ticket'], 10.0)
        self.assertTrue(any(m.label == 'Geschätzter Gesamtwert' and m.value.startswith('≈') for m in app.metric))

    def test_search_and_filter_narrow_the_list(self):
        app = self.open()
        app.text_input(key='inv_text').set_value('ticket').run()
        self.assertEqual(list(self.rows(app)['Item']), ['Non-Craftable Tour of Duty Ticket'])
        app.text_input(key='inv_text').set_value('').run()
        app.selectbox(key='inv_kind').select('Nicht handelbar').run()
        self.assertEqual(list(self.rows(app)['Item']), ['Mann Co. Supply Crate Key'])
        self.assertFalse(app.exception)

    def test_select_all_shown_ticks_every_row_and_clear_empties(self):
        app = self.open()
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state['inv_selected']), 3)
        self.assertTrue(all(self.rows(app)['Auswählen']))
        self.assertTrue(any('3 Varianten' in m.value and 'Stück gewählt' in m.value for m in app.markdown))
        next(b for b in app.button if b.label == 'Auswahl leeren').click().run()
        self.assertEqual(app.session_state['inv_selected'], set())
        self.assertFalse(any(self.rows(app)['Auswählen']))

    def test_ticking_rows_selects_them_and_the_sale_check_runs_for_those_only(self):
        app = self.open()
        app.session_state['inv_editor_0__Alle_Reihenfolge im Inventar'] = {'edited_rows': {0: {'Auswählen': True}}, 'added_rows': [], 'deleted_rows': []}
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state['inv_selected']), 1)
        button = next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen'))
        self.assertEqual(button.label, 'Auswahl auf Verkaufschancen prüfen (1)')
        button.click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.collect.call_count, 1)  # one variant asked, not all
        self.assertTrue(any('Geprüft: Auswahl (1 Varianten, 1 Stück)' in c.value for c in app.caption))
        revenue = next(m for m in app.metric if m.label.startswith('Erlös der gewählten Mengen'))
        self.assertTrue(revenue.value.startswith('≈'))

    def test_blocked_items_can_be_ticked_but_are_not_sent_to_the_sale_check(self):
        app = self.open()
        app.selectbox(key='inv_kind').select('Nicht handelbar').run()
        app.session_state['inv_editor_0__Nicht handelbar_Reihenfolge im Inventar'] = {'edited_rows': {0: {'Auswählen': True}}, 'added_rows': [], 'deleted_rows': []}
        app.run()
        self.assertEqual(len(app.session_state['inv_selected']), 1)
        button = next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen'))
        self.assertTrue(button.disabled)
        self.assertTrue(any('nicht automatisch' in c.value for c in app.caption))

    def test_compare_button_opens_the_price_comparison_for_that_item(self):
        app = self.open()
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        buttons = [b for b in app.button if b.label == 'Preise vergleichen']
        self.assertEqual(len(buttons), 2)  # the blocked key has no variant code, so nothing to compare
        buttons[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['desk_mode'], 'Preisvergleich')
        self.assertEqual(app.session_state['variant']['sku'], '725;6;uncraftable')
        self.assertEqual(app.session_state['results'][0]['name'], 'Non-Craftable Tour of Duty Ticket')
        self.assertTrue(any(s.value == 'Non-Craftable Tour of Duty Ticket' for s in app.subheader))

    def test_a_new_inventory_clears_the_selection(self):
        app = self.open()
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        self.assertTrue(app.session_state['inv_selected'])
        next(b for b in app.button if b.label == 'TF2-Inventar einlesen').click().run()
        self.assertEqual(app.session_state['inv_selected'], set())


if __name__ == '__main__':
    unittest.main()
