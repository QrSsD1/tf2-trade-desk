import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from test_notify import chimes
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from market import Listing

ID='76561199100000000'


class InventoryViewTests(unittest.TestCase):
    @patch('inventory_view.reference_catalog')
    @patch('inventory_view.load_inventory_pages')
    @patch('inventory_view.reference_price',return_value={'buy':{'metal':73},'sell':{'metal':75}})
    @patch('inventory_sales.collect_listings')
    def test_inventory_import_and_highlighted_sale(self,collect,key,pages,catalog):
        catalog.return_value=[{'name':'Non-Craftable Tour of Duty Ticket','sku':'725;6;uncraftable',
                               'buy':{'metal':9},'sell':{'metal':11},'time':time.time()}]
        desc={'classid':'1','instanceid':'0','tradable':1,'market_hash_name':'Tour of Duty Ticket',
              'tags':[{'category':'Quality','internal_name':'Unique'}],
              'descriptions':[{'value':'( Not Usable in Crafting )'}]}
        pages.return_value=([{'assetid':'1','classid':'1','amount':'1'}],{('1','0'):desc})
        collect.return_value=([Listing('buy',{'metal':15},'Buyer','STN.Trading',
                                  'https://stntrading.eu/item/tf2/test',stock=2)],[],[])
        app=AppTest.from_file(str(Path(__file__).with_name('app.py')),default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        app.text_input(key='inventory_profile').set_value(ID).run()
        next(b for b in app.button if b.label=='TF2-Inventar einlesen').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(next(m.value for m in app.metric if m.label=='Handelbare Items'),'1')
        next(b for b in app.button if b.label=='Alle handelbaren Varianten auf Verkaufschancen prüfen').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(x.value=='BESONDERS GUTES VERKAUFSANGEBOT' for x in app.success))
        self.assertEqual(len(chimes(app)),1)  # finished-scan sound
        self.assertEqual(next(m.value for m in app.metric if m.label=='Angebotener Ankaufpreis'),'15,00 Ref')
        self.assertTrue(any(b.label=='Verkaufsangebot prüfen und öffnen' for b in app.button))

    @patch('inventory_view.reference_catalog')
    @patch('inventory_view.load_inventory_pages')
    @patch('inventory_view.reference_price',return_value={'buy':{'metal':73},'sell':{'metal':75}})
    @patch('inventory_sales.collect_listings')
    def test_pasted_inventory_works_when_steam_blocks_and_best_deals_are_listed(self,collect,key,pages,catalog):
        import json
        from market import MarketError
        pages.side_effect=MarketError('Steam begrenzt (429)')
        catalog.return_value=[{'name':'Non-Craftable Tour of Duty Ticket','sku':'725;6;uncraftable',
                               'buy':{'metal':9},'sell':{'metal':11},'time':time.time()}]
        desc={'classid':'1','instanceid':'0','tradable':1,'market_hash_name':'Tour of Duty Ticket',
              'tags':[{'category':'Quality','internal_name':'Unique'}],
              'descriptions':[{'value':'( Not Usable in Crafting )'}]}
        text=json.dumps({'success':1,'total_inventory_count':1,'assets':[{'assetid':'1','classid':'1','amount':'1'}],'descriptions':[desc]})
        collect.return_value=([Listing('buy',{'metal':15},'Buyer','STN.Trading',
                                  'https://stntrading.eu/item/tf2/test',stock=2)],[],[])
        app=AppTest.from_file(str(Path(__file__).with_name('app.py')),default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        app.text_input(key='inventory_profile').set_value(ID).run()
        next(b for b in app.button if b.label=='TF2-Inventar einlesen').click().run()
        self.assertTrue(any('Inventar aus deinem' in e.value or 'Steam begrenzt' in e.value for e in app.error))
        app.text_area(key='inventory_paste').set_value(text).run()
        next(b for b in app.button if b.label=='Inventar importieren').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(next(m.value for m in app.metric if m.label=='Handelbare Items'),'1')
        next(b for b in app.button if b.label=='Alle handelbaren Varianten auf Verkaufschancen prüfen').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any('Beste Deals' in s.value for s in app.subheader))
        table=app.dataframe[-3] if len(app.dataframe)>=3 else None
        frames=[d.value for d in app.dataframe]
        deal=next(f for f in frames if 'Gesamtvorteil (Ref)' in f.columns)
        self.assertEqual(deal.iloc[0]['Quelle'],'STN.Trading')
        self.assertEqual(deal.iloc[0]['★'],'besonders gut')

    @patch('inventory_view.reference_catalog')
    @patch('inventory_view.load_inventory_pages')
    @patch('inventory_view.reference_price',return_value={'buy':{'metal':73},'sell':{'metal':75}})
    @patch('inventory_sales.collect_listings')
    def test_same_variant_with_different_sheens_does_not_crash(self,collect,key,pages,catalog):
        # Two Professional Killstreak Rocket Launchers that only differ in sheen: same SKU, two rows.
        catalog.return_value=[{'name':'Professional Killstreak Rocket Launcher','sku':'18;6;kt-3',
                               'buy':{'metal':30},'sell':{'metal':32},'time':time.time()}]
        def desc(classid,sheen):
            return {'classid':classid,'instanceid':'0','tradable':1,
                    'market_hash_name':'Professional Killstreak Rocket Launcher',
                    'tags':[{'category':'Quality','internal_name':'Unique'}],
                    'app_data':{'def_index':'18','quality':'6'},
                    'descriptions':[{'value':'Killstreaker: Hypno-Beam'},{'value':'Sheen: '+sheen}]}
        pages.return_value=([{'assetid':'1','classid':'1','amount':'1'},{'assetid':'2','classid':'2','amount':'1'}],
                            {('1','0'):desc('1','Team Shine'),('2','0'):desc('2','Hot Rod')})
        collect.return_value=([Listing('buy',{'metal':40},'Buyer','STN.Trading',
                                       'https://stntrading.eu/item/tf2/test',stock=5)],[],[])
        app=AppTest.from_file(str(Path(__file__).with_name('app.py')),default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Mein Inventar').run()
        app.text_input(key='inventory_profile').set_value(ID).run()
        next(b for b in app.button if b.label=='TF2-Inventar einlesen').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(next(m.value for m in app.metric if m.label=='Eindeutige Varianten'),'2')
        next(b for b in app.button if b.label=='Alle handelbaren Varianten auf Verkaufschancen prüfen').click().run()
        self.assertFalse(app.exception)
        # one card per variant, plus the card of the item the "Abarbeiten" list is on
        self.assertEqual(len([b for b in app.button if b.label=='Verkaufsangebot prüfen und öffnen']),3)


if __name__=='__main__':unittest.main()
