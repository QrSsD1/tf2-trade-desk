import testenv  # noqa: F401  (must stay first: isolates the key store)
import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import inventory_grid as ig
import inventory_list as il
from steam_inventory import InventoryItem, parse_inventory, visuals
from test_inventory_list import ITEMS, KEY, KS, TICKET, ID, ListViewTests


class FakeState(dict):
    """Stands in for st.session_state inside the click callbacks."""
    __getattr__ = dict.get

    def __setattr__(self, name, value):
        self[name] = value


class GridLogicTests(unittest.TestCase):
    def test_image_address_only_for_steam_hashes(self):
        good = 'fWFc82js0fmoRAP-qOIPu5THSWqf_SmTELLqcUywGkijVjZULUrsm1j'
        self.assertEqual(ig.icon_url(good), ig.CDN + good + '/96fx96f')
        for bad in ('', 'short', 'a/b' * 10, 'x' * 20 + '"onerror="x', 'javascript:alert(1)//xxxxxxxxxx', 'a' * 401):
            self.assertEqual(ig.icon_url(bad), '', bad)

    def test_border_colour_from_steam_else_from_quality_and_never_free_text(self):
        steam = InventoryItem('A', '1;11', ('1',), 1, color='CF6A32')
        self.assertEqual(ig.tile_color(steam), '#CF6A32')
        self.assertEqual(ig.tile_color(InventoryItem('B', '1;5;u13', ('1',), 1)), '#8650AC')
        self.assertEqual(ig.tile_color(InventoryItem('C', None, ('1',), 1)), '#B2B2B2')
        self.assertEqual(ig.tile_color(InventoryItem('D', '1;6', ('1',), 1, color='red;}</style>')), '#FFD700')

    def test_tile_carries_everything_the_hover_card_shows(self):
        item = InventoryItem('Strange Rocket Launcher', '18;11', ('9',), 3, ('Sheen: Team Shine',), '', True,
                             'a' * 30, 'CF6A32', 'Level 1 Rocket Launcher', (('Sheen: Team Shine', '7EA9D1'), ('Plain', '')))
        tile = ig.tile(item, 'k', 'Handelbar', 'Marktwert ≈ 1 Key pro Stück')
        self.assertEqual(tile['meta'], ['Level 1 Rocket Launcher', 'Anzahl: 3', 'Handelbar', 'Marktwert ≈ 1 Key pro Stück'])
        self.assertEqual(tile['lines'], [['Sheen: Team Shine', '#7EA9D1'], ['Plain', '']])
        self.assertEqual((tile['qty'], tile['tradable'], tile['sku'], tile['color']), (3, True, '18;11', '#CF6A32'))
        self.assertTrue(tile['icon'].startswith(ig.CDN))
        json.dumps(tile)  # must be sendable to the browser

    def test_picks(self):
        self.assertEqual(ig.apply_pick({'a'}, 'toggle', ['a', 'b']), {'b'})
        self.assertEqual(ig.apply_pick({'a'}, 'set', ['b', 'c']), {'a', 'b', 'c'})
        self.assertEqual(ig.apply_pick({'a', 'b'}, 'unset', ['b']), {'a'})

    def test_click_payloads_are_checked(self):
        valid = {'a', 'b'}
        self.assertEqual(ig.read_pick({'op': 'toggle', 'keys': ['a', 'zzz']}, valid), ('toggle', ['a']))  # unknown key dropped
        for bad in (None, 'x', {'op': 'delete', 'keys': ['a']}, {'op': 'set', 'keys': 'a'}, {'op': 'set', 'keys': ['zzz']},
                    {'op': 'set', 'keys': [1, 2]}, {'op': 'set'}):
            self.assertIsNone(ig.read_pick(bad, valid), bad)

    def test_callbacks_update_the_selection_and_open_the_comparison(self):
        inventory = type('Inv', (), {'items': (TICKET, KS)})()
        state = FakeState(inv_valid_keys={il.item_key(TICKET), il.item_key(KS)}, inv_selected=set(), inv_rev=0,
                          loaded_inventory=inventory)
        state['inv_grid'] = {'pick': {'op': 'toggle', 'keys': [il.item_key(TICKET)], 'n': 1}}
        with patch.object(ig.st, 'session_state', state), patch.object(il.st, 'session_state', state):
            ig.on_pick()
            self.assertEqual(state['inv_selected'], {il.item_key(TICKET)})
            self.assertEqual(state['inv_rev'], 1)  # the table view re-reads the selection
            state['inv_grid'] = {'open': {'key': il.item_key(KS), 'n': 2}}
            ig.on_open()
        self.assertEqual(state['desk_mode'], 'Preisvergleich')
        self.assertEqual(state['variant'], {'name': KS.name, 'sku': '205;11;kt-3'})

    def test_open_ignores_items_without_a_variant_code_and_garbage(self):
        inventory = type('Inv', (), {'items': (KEY,)})()
        state = FakeState(loaded_inventory=inventory)
        state['inv_grid'] = {'open': {'key': il.item_key(KEY)}}
        with patch.object(ig.st, 'session_state', state), patch.object(il.st, 'session_state', state):
            ig.on_open()
            state['inv_grid'] = {'open': 'garbage'}
            ig.on_open()
        self.assertNotIn('desk_mode', state)

    def test_sorting(self):
        values = {'725;6;uncraftable': Decimal(315), '205;11;kt-3': Decimal(90)}

        def names(mode):
            return [i.name for i in il.sort_items(ITEMS, mode, values)]
        self.assertEqual(names(il.SORTS[0]), [i.name for i in ITEMS])
        self.assertEqual(names(il.SORTS[1])[:2], [TICKET.name, KS.name])   # 35 Ref, then 10 Ref; unpriced last
        self.assertEqual(names(il.SORTS[2])[:2], [TICKET.name, KS.name])
        self.assertEqual(names(il.SORTS[3])[0], KEY.name)
        self.assertEqual(names(il.SORTS[4])[0], KEY.name)                  # 3 pieces


class SchemaIconTests(unittest.TestCase):
    def setUp(self):
        ig.schema_icons.cache_clear()
        self.addCleanup(ig.schema_icons.cache_clear)

    def test_schema_pictures_are_https_valve_images_only(self):
        rows = [{'defindex': 205, 'image_url': 'http://media.steampowered.com/apps/440/icons/w_rocketlauncher.0d0d.png'},
                {'defindex': 1, 'image_url': 'http://evil.example/apps/440/icons/x.png'},
                {'defindex': 2, 'image_url': 'http://media.steampowered.com/apps/440/icons/x.png"onerror="y'},
                {'defindex': 3, 'image_url': None}, {'image_url': 'http://media.steampowered.com/apps/440/icons/a.png'}]
        with patch('market.catalog', return_value=rows):
            icons = ig.schema_icons()
        self.assertEqual(icons, {'205': 'https://media.steampowered.com/apps/440/icons/w_rocketlauncher.0d0d.png'})
        self.assertEqual(ig.fallback_icon(InventoryItem('X', '205;11;kt-3', ('1',), 1)), icons['205'])
        self.assertEqual(ig.fallback_icon(InventoryItem('X', None, ('1',), 1)), '')
        self.assertEqual(ig.fallback_icon(InventoryItem('X', '999;6', ('1',), 1)), '')

    def test_the_grid_still_works_when_the_schema_cannot_be_loaded(self):
        with patch('market.catalog', side_effect=RuntimeError('offline')):
            self.assertEqual(ig.schema_icons(), {})


class SteamVisualsTests(unittest.TestCase):
    def test_item_pictures_colours_and_description_lines_are_kept_for_the_grid(self):
        icon = 'fWFc82js0fmoRAP-qOIPu5THSWqf_SmTELLqcUywGkijVjZULUrsm1j'
        desc = {'classid': '1', 'instanceid': '0', 'tradable': 1, 'market_hash_name': 'Tour of Duty Ticket',
                'tags': [{'category': 'Quality', 'internal_name': 'Unique'}],
                'descriptions': [{'value': '( Not Usable in Crafting )'}, {'value': '<span>Sheen: Team Shine</span>', 'color': '7ea9d1'}],
                'icon_url': icon, 'name_color': 'ffd700', 'type': 'MvM Ticket'}
        inv = parse_inventory(ID, [{'assetid': '1', 'classid': '1'}], {('1', '0'): desc},
                              [{'name': 'Non-Craftable Tour of Duty Ticket', 'sku': '725;6;uncraftable'}])
        item = inv.items[0]
        self.assertEqual((item.icon, item.color, item.kind), (icon, 'FFD700', 'MvM Ticket'))
        self.assertEqual(item.lines, (('( Not Usable in Crafting )', ''), ('Sheen: Team Shine', '7EA9D1')))

    def test_visuals_reject_anything_that_is_not_a_hash_or_a_colour(self):
        icon, color, kind, lines = visuals({'icon_url': 'x"onerror="y', 'name_color': 'red;}', 'type': 'T', 'descriptions': [
            {'value': '<b>bold</b> <i>text</i>', 'color': 'url(x)'}, {'value': ''}, 'junk', {'value': 'ok', 'color': '00ff00'}]})
        self.assertEqual((icon, color), ('', ''))
        self.assertEqual(lines, (('bold text', ''), ('ok', '00FF00')))
        self.assertEqual(visuals(None), ('', '', '', ()))
        self.assertEqual(len(visuals({'descriptions': [{'value': str(i)} for i in range(99)]})[3]), 30)


class GridViewTests(unittest.TestCase):
    def setUp(self):
        self.helper = ListViewTests('test_every_item_is_listed_including_the_blocked_one_with_a_value_estimate')
        self.helper.setUp()
        self.addCleanup(self.helper.doCleanups)

    def data(self, app):
        elements = app.get('bidi_component')
        self.assertEqual(len(elements), 1)
        return json.loads(elements[0].proto.json)

    def test_picture_grid_is_the_default_view_with_every_item(self):
        app = self.helper.open(view='Bilder')
        data = self.data(app)
        self.assertEqual(sorted(t['name'] for t in data['tiles']), sorted(
            ['Non-Craftable Tour of Duty Ticket', 'Strange Professional Killstreak Rocket Launcher', 'Mann Co. Supply Crate Key']))
        by_name = {t['name']: t for t in data['tiles']}
        ks = by_name['Strange Professional Killstreak Rocket Launcher']
        self.assertTrue(any('Sheen: Team Shine' in line[0] for line in ks['lines']))
        self.assertTrue(any(m.startswith('Marktwert') for m in ks['meta']))
        self.assertFalse(by_name['Mann Co. Supply Crate Key']['tradable'])
        self.assertEqual(by_name['Non-Craftable Tour of Duty Ticket']['qty'], 2)
        # Steam sent no picture for the ticket, so the item schema's picture is used; the others stay on their name
        self.assertTrue(by_name['Non-Craftable Tour of Duty Ticket']['icon'].startswith(ig.SCHEMA_CDN))
        self.assertEqual(ks['icon'], '')
        self.assertFalse(app.data_editor)  # the table is the other view
        self.assertEqual(data['selected'], [])

    def test_filter_search_and_sort_reach_the_grid(self):
        app = self.helper.open(view='Bilder')
        app.text_input(key='inv_text').set_value('ticket').run()
        self.assertEqual([t['name'] for t in self.data(app)['tiles']], ['Non-Craftable Tour of Duty Ticket'])
        app.text_input(key='inv_text').set_value('').run()
        app.selectbox(key='inv_sort').select('Name A–Z').run()
        names = [t['name'] for t in self.data(app)['tiles']]
        self.assertEqual(names, sorted(names, key=str.casefold))

    def test_selection_buttons_drive_the_grid_and_the_actions(self):
        app = self.helper.open(view='Bilder')
        next(b for b in app.button if b.label == 'Alle angezeigten auswählen').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(self.data(app)['selected']), 3)
        self.assertTrue(any('3 Varianten' in m.value and 'Stück gewählt' in m.value for m in app.markdown))
        # the comparison list below the grid works exactly as with the table
        self.assertEqual(len([b for b in app.button if b.label == 'Preise vergleichen']), 2)
        app.segmented_control(key='inv_view').set_value('Tabelle').run()
        self.assertTrue(all(app.data_editor[0].value['Auswählen']))  # the table starts from the grid's selection
        next(b for b in app.button if b.label == 'Auswahl leeren').click().run()
        app.segmented_control(key='inv_view').set_value('Bilder').run()
        self.assertEqual(self.data(app)['selected'], [])


if __name__ == '__main__':
    unittest.main()
