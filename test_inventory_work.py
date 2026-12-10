import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import streamlit as st

import inventory_list as il
from market import Listing
from test_inventory_list import KS, TICKET, ListViewTests

TABLE_KEY = 'inv_editor_0__Alle_Reihenfolge im Inventar'


def statuses(app):
    """The progress table of the work list: status words in list order."""
    table = next(d.value for d in app.dataframe if 'Status' in d.value.columns and 'Jetzt' in d.value.columns)
    return [text.split(' ', 1)[1] for text in table['Status']]


class Base(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()  # price pages are cached for a minute; tests must not see each other's
        self.addCleanup(st.cache_data.clear)
        self.helper = ListViewTests('test_every_item_is_listed_including_the_blocked_one_with_a_value_estimate')
        self.helper.setUp()
        self.addCleanup(self.helper.doCleanups)

    def selected_and_scanned(self):
        app = self.helper.open(view='Tabelle')
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen')).click().run()
        self.assertFalse(app.exception)
        return app


class SelectionSurvivesTests(Base):
    def test_a_ticked_table_keeps_its_ticks_after_a_visit_to_another_area(self):
        app = self.helper.open(view='Tabelle')
        app.session_state[TABLE_KEY] = {'edited_rows': {0: {'Auswählen': True}, 1: {'Auswählen': True}},
                                        'added_rows': [], 'deleted_rows': []}
        app.run()
        self.assertEqual(len(app.session_state['inv_selected']), 2)
        app.radio(key='desk_mode').set_value('Preisvergleich').run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state['inv_selected']), 2)  # nothing had to be selected again
        ticks = list(app.data_editor[0].value['Auswählen'])
        self.assertEqual(ticks.count(True), 2)

    def test_the_picture_grid_keeps_the_selection_too(self):
        app = self.helper.open(view='Bilder')
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        app.radio(key='desk_mode').set_value('Preisvergleich').run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        self.assertEqual(len(app.session_state['inv_selected']), 3)

    def test_chosen_amounts_and_the_scan_survive_the_visit_as_well(self):
        app = self.selected_and_scanned()
        next(b for b in app.button if b.label == 'Max').click().run()
        app.radio(key='desk_mode').set_value('Preisvergleich').run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        self.assertFalse(app.exception)
        self.assertTrue(any(s.value.startswith('Abarbeiten') for s in app.subheader))  # the results are still there
        self.assertEqual(max(app.session_state['inv_qty'].values()), 2)


class WorkListTests(Base):
    def test_the_list_offers_every_scanned_item_and_steps_through_them(self):
        app = self.selected_and_scanned()
        pick = app.selectbox(key='work_pick')
        self.assertEqual(len(pick.options), 2)  # the ticket and the killstreak weapon; the blocked key is not scanned
        first = pick.value
        next(b for b in app.button if b.label == 'Nächstes ▶').click().run()
        self.assertNotEqual(app.selectbox(key='work_pick').value, first)
        next(b for b in app.button if b.label == '◀ Voriges').click().run()
        self.assertEqual(app.selectbox(key='work_pick').value, first)
        self.assertEqual(statuses(app), ['offen', 'offen'])
        self.assertTrue(any('0 von 2 als verkauft markiert' in p.text for p in app.progress))

    def test_marking_sold_moves_on_and_keeps_the_rest_of_the_list(self):
        app = self.selected_and_scanned()
        first = app.selectbox(key='work_pick').value
        next(b for b in app.button if b.label == 'Als verkauft markieren und weiter').click().run()
        self.assertFalse(app.exception)
        pick = app.selectbox(key='work_pick')
        self.assertNotEqual(pick.value, first)                                   # jumped to the other item
        self.assertEqual(sorted(statuses(app)), ['offen', 'verkauft'])
        self.assertTrue(any('1 von 2 als verkauft markiert' in p.text for p in app.progress))
        next(b for b in app.button if b.label == 'Als verkauft markieren und weiter').click().run()
        self.assertTrue(any('2 von 2 als verkauft markiert' in p.text for p in app.progress))
        self.assertTrue(next(b for b in app.button if b.label == 'Nächstes offenes Item').disabled)
        next(b for b in app.button if b.label == 'Wieder auf offen setzen').click().run()
        self.assertEqual(sorted(statuses(app)), ['offen', 'verkauft'])
        self.assertFalse(next(b for b in app.button if b.label == 'Nächstes offenes Item').disabled)

    def test_next_open_skips_what_is_sold(self):
        app = self.selected_and_scanned()
        first = app.selectbox(key='work_pick').value
        next(b for b in app.button if b.label == 'Nächstes ▶').click().run()
        second = app.selectbox(key='work_pick').value
        next(b for b in app.button if b.label == 'Als verkauft markieren und weiter').click().run()
        self.assertEqual(app.selectbox(key='work_pick').value, first)           # the sold one is skipped
        next(b for b in app.button if b.label == 'Nächstes offenes Item').click().run()
        self.assertEqual(app.selectbox(key='work_pick').value, first)           # only one item is left open
        self.assertNotEqual(first, second)

    def test_opening_an_offer_marks_the_item_and_the_other_items_stay_one_click_away(self):
        offer = Listing('buy', {'metal': 15}, 'Buyer', 'STN.Trading', 'https://stntrading.eu/item/tf2/x', stock=2)
        app = self.selected_and_scanned()
        with patch('inventory_view.recheck_sale', return_value=SimpleNamespace(offer=offer)):
            next(b for b in app.button if b.label == 'Verkaufsangebot prüfen und öffnen').click().run()
        self.assertFalse(app.exception)
        self.assertIn('geöffnet', statuses(app))
        self.assertTrue(any('neuen Tab' in s.value for s in app.success))        # the offer went into a tab
        next(b for b in app.button if b.label == 'Nächstes ▶').click().run()    # and the next item is right there
        self.assertFalse(app.exception)
        self.assertTrue(any(b.label == 'Verkaufsangebot prüfen und öffnen' for b in app.button))

    def test_a_new_scan_starts_a_fresh_list(self):
        app = self.selected_and_scanned()
        next(b for b in app.button if b.label == 'Als verkauft markieren und weiter').click().run()
        next(b for b in app.button if b.label.startswith('Auswahl auf Verkaufschancen prüfen')).click().run()
        self.assertNotIn('verkauft', statuses(app))


class CompareNavTests(Base):
    def compare_first(self):
        app = self.helper.open(view='Tabelle')
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        next(b for b in app.button if b.label == 'Preise vergleichen').click().run()
        self.assertFalse(app.exception)
        return app

    def test_comparing_an_inventory_item_offers_back_previous_and_next(self):
        app = self.compare_first()
        self.assertEqual(app.session_state['desk_mode'], 'Preisvergleich')
        self.assertTrue(any('Item 1 von 2' in c.value for c in app.caption))
        self.assertTrue(any(b.label == '← Zurück zum Inventar' for b in app.button))
        first = app.session_state['variant']['sku']
        next(b for b in app.button if b.label == 'Nächstes Item ▶').click().run()
        self.assertFalse(app.exception)
        second = app.session_state['variant']['sku']
        self.assertNotEqual(first, second)
        self.assertTrue(any('Item 2 von 2' in c.value for c in app.caption))
        next(b for b in app.button if b.label == 'Nächstes Item ▶').click().run()       # wraps around
        self.assertEqual(app.session_state['variant']['sku'], first)
        next(b for b in app.button if b.label == '◀ Voriges Item').click().run()
        self.assertEqual(app.session_state['variant']['sku'], second)

    def test_the_next_item_comes_with_its_chosen_amount(self):
        app = self.helper.open(view='Tabelle')
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        for button in [b for b in app.button if b.label == 'Max']:
            if not button.disabled:
                button.click().run()
                break
        next(b for b in app.button if b.label == 'Preise vergleichen').click().run()
        first_amount = app.session_state['compare_qty']
        next(b for b in app.button if b.label == 'Nächstes Item ▶').click().run()
        self.assertFalse(app.exception)
        chosen = il.chosen_quantity
        # whichever row is shown, "Anzahl" equals the amount chosen for it
        shown = app.session_state['variant']['sku']
        item = TICKET if shown == TICKET.sku else KS
        with patch.object(il.st, 'session_state', {'inv_qty': app.session_state['inv_qty']}):
            self.assertEqual(app.session_state['compare_qty'], chosen(item))
        self.assertIsInstance(first_amount, int)

    def test_back_returns_to_the_untouched_selection(self):
        app = self.compare_first()
        next(b for b in app.button if b.label == '← Zurück zum Inventar').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['desk_mode'], 'Mein Inventar')
        self.assertEqual(len(app.session_state['inv_selected']), 3)
        self.assertTrue(all(app.data_editor[0].value['Auswählen']))

    def test_a_search_outside_the_selection_has_no_item_stepper(self):
        app = self.compare_first()
        app.button(key='pick_Ticket').click().run()  # a quick pick starts a fresh search
        self.assertFalse(app.exception)
        self.assertFalse(any(b.label == 'Nächstes Item ▶' for b in app.button))
        self.assertFalse(any(b.label == '← Zurück zum Inventar' for b in app.button))


if __name__ == '__main__':
    unittest.main()
