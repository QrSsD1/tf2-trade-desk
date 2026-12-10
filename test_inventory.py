import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from decimal import Decimal
from unittest.mock import patch

from market import Listing
from steam_inventory import (parse_inventory,load_inventory_pages,resolve_steamid,InventoryItem)
from inventory_sales import evaluate_sale,SaleFilters,recheck_sale

ID='76561199100000000'


def description(name='Unusual Splitting Headache',quality='Unusual',lines=None,tradable=1):
    return {'classid':'1','instanceid':'0','tradable':tradable,'market_hash_name':name,
            'tags':[{'category':'Quality','internal_name':quality}],
            'descriptions':[{'value':line} for line in (lines or [])]}


class InventoryTests(unittest.TestCase):
    def test_exact_unusual_effect_and_stack_grouping(self):
        d=description(lines=['★ Unusual Effect: Sapped'])
        records=[{'name':'Sapped Splitting Headache','sku':'31390;5;u295'},
                 {'name':'Green Energy Splitting Headache','sku':'31390;5;u9'}]
        assets=[{'assetid':str(i),'classid':'1','instanceid':'0','amount':'1'} for i in [1,2]]
        inv=parse_inventory(ID,assets,{('1','0'):d},records)
        self.assertEqual(len(inv.items),1)
        self.assertEqual(inv.items[0].sku,'31390;5;u295')
        self.assertEqual(inv.items[0].quantity,2)

    @patch('steam_inventory.resolve_variant')
    def test_missing_effect_does_not_fall_back_to_base_unusual(self,resolve):
        inv=parse_inventory(ID,[{'assetid':'1','classid':'1'}],{('1','0'):description()})
        self.assertIsNone(inv.items[0].sku)
        resolve.assert_not_called()

    def test_noncraftable_ticket_and_nontradable_assets(self):
        d=description('Tour of Duty Ticket','Unique',['( Not Usable in Crafting )'])
        blocked=dict(description('Other','Unique'),classid='2',tradable=0)
        inv=parse_inventory(ID,[{'assetid':'1','classid':'1'},{'assetid':'2','classid':'2'}],
                            {('1','0'):d,('2','0'):blocked},[{'name':'Non-Craftable Tour of Duty Ticket','sku':'725;6;uncraftable'}])
        self.assertEqual(inv.nontradable,1)
        # the blocked item is listed too (so the whole inventory is visible), but cannot be traded
        self.assertEqual(len(inv.items),2)
        self.assertEqual(inv.items[0].sku,'725;6;uncraftable')
        self.assertTrue(inv.items[0].tradable)
        blocked=inv.items[1]
        self.assertEqual((blocked.name,blocked.sku,blocked.tradable,blocked.reason),('Other',None,False,'Nicht handelbar'))

    def test_paint_is_flagged_for_manual_comparison(self):
        d=description('Vintage Team Captain','Vintage',['Paint Color: Pink as Hell'])
        inv=parse_inventory(ID,[{'assetid':'1','classid':'1'}],{('1','0'):d},[{'name':'Vintage Team Captain','sku':'378;3'}])
        self.assertTrue(inv.items[0].reason)
        self.assertTrue(inv.items[0].notes)

    @patch('steam_inventory.get')
    def test_inventory_pagination(self,get):
        get.return_value.json.side_effect=[
            {'success':1,'assets':[{'assetid':'1'}],'descriptions':[],'more_items':1,'last_assetid':'1'},
            {'success':1,'assets':[{'assetid':'2'}],'descriptions':[],'more_items':0,'total_inventory_count':2}]
        assets,_=load_inventory_pages(ID)
        self.assertEqual(len(assets),2)
        self.assertEqual(get.call_args.kwargs['params']['start_assetid'],'1')

    def test_profile_input_only_accepts_original_steam_urls(self):
        self.assertEqual(resolve_steamid(ID),ID)
        self.assertEqual(resolve_steamid('https://steamcommunity.com/profiles/'+ID),ID)
        with self.assertRaises(Exception):resolve_steamid('https://steamcommunity.com.evil.example/profiles/'+ID)


class InventorySaleTests(unittest.TestCase):
    def item(self,**kwargs):return InventoryItem('Sapped Splitting Headache','31390;5;u295',('1',),2,**kwargs)
    def bid(self,price=15,stock=2,**kwargs):
        return Listing('buy',{'metal':price},'Buyer','STN.Trading','https://stntrading.eu/item/tf2/test',stock=stock,**kwargs)
    def quote(self,now):return {'buy':{'metal':9},'sell':{'metal':11},'time':now}

    def test_good_offer_requires_both_thresholds_and_fresh_reference(self):
        now=time.time()
        result=evaluate_sale(self.item(),[self.bid()],self.quote(now),660,SaleFilters(),now=now)
        self.assertTrue(result.exceptional)
        self.assertEqual(result.advantage_scrap,45)
        self.assertEqual(result.advantage_percent,50)
        old=evaluate_sale(self.item(),[self.bid()],self.quote(now-9*86400),660,SaleFilters(),now=now)
        self.assertFalse(old.exceptional)
        unknown=evaluate_sale(self.item(),[self.bid(stock=None)],self.quote(now),660,SaleFilters(),now=now)
        self.assertFalse(unknown.exceptional)

    def test_self_orders_cash_and_premium_items_are_not_special(self):
        now=time.time()
        own=self.bid(steamid=ID)
        self.assertIsNone(evaluate_sale(self.item(),[own],self.quote(now),660,SaleFilters(),ID).offer)
        cash=Listing('buy',{'usd':100},'Buyer','STN.Trading','url',stock=2)
        self.assertIsNone(evaluate_sale(self.item(),[cash],self.quote(now),660,SaleFilters()).offer)
        self.assertIsNone(evaluate_sale(self.item(reason='Paint'),[self.bid()],self.quote(now),660,SaleFilters()).offer)

    @patch('inventory_sales.collect_listings',return_value=([],[],[]))
    def test_changed_offer_is_blocked_before_opening(self,collect):
        r=evaluate_sale(self.item(),[self.bid()],self.quote(time.time()),660,SaleFilters())
        with self.assertRaises(Exception):recheck_sale(r,ID,660,SaleFilters())


if __name__=='__main__':unittest.main()


class ImportTests(unittest.TestCase):
    def page(self,assets,total,more=False,last=''):
        import json
        return json.dumps({'success':1,'assets':[{'assetid':str(a),'classid':'1','instanceid':'0','amount':'1'} for a in assets],
                           'descriptions':[description('Tour of Duty Ticket','Unique')],
                           'total_inventory_count':total,'more_items':1 if more else 0,'last_assetid':last})

    def test_single_page_import_needs_no_request_to_steam(self):
        from steam_inventory import import_inventory
        with patch('steam_inventory.get') as net:
            assets,descriptions=import_inventory(self.page([1,2],2))
        net.assert_not_called()
        self.assertEqual(len(assets),2)
        self.assertIn(('1','0'),descriptions)

    def test_pages_pasted_one_after_another_are_merged(self):
        from steam_inventory import import_inventory
        text=self.page([1,2],4,True,'2')+'\n'+self.page([3,4],4)
        assets,_=import_inventory(text)
        self.assertEqual([a['assetid'] for a in assets],['1','2','3','4'])

    def test_incomplete_inventory_is_rejected_with_next_address(self):
        from steam_inventory import import_inventory
        from market import MarketError
        with self.assertRaises(MarketError) as raised:
            import_inventory(self.page([1,2],4,True,'2'))
        self.assertIn('start_assetid=2',str(raised.exception))

    def test_garbage_and_error_documents_are_rejected(self):
        from steam_inventory import import_inventory
        from market import MarketError
        for bad in ['','hallo','{"success":false}','{"error":"Too Many Requests"}','[1,2]']:
            with self.assertRaises(MarketError):
                import_inventory(bad)

    def test_blocked_steam_points_to_the_import(self):
        from market import MarketError,SourcePaused
        error=SourcePaused('steamcommunity.com: pausiert'); error.status=429
        with patch('steam_inventory.get',side_effect=error):
            with self.assertRaises(MarketError) as raised:
                load_inventory_pages(ID)
        self.assertIn('Inventar aus deinem eigenen Browser einfügen',str(raised.exception))


class ApiRouteTests(unittest.TestCase):
    KEY='0123456789ABCDEF0123456789ABCDEF'

    def reply(self,payload):
        from unittest.mock import Mock
        r=Mock(); r.json.return_value=payload; return r

    def test_official_api_is_used_first_and_wrapped_response_is_read(self):
        payload={'response':{'assets':[{'assetid':'1','classid':'1','instanceid':'0','amount':'1'}],
                             'descriptions':[description('Tour of Duty Ticket','Unique')],'total_inventory_count':1}}
        with patch('steam_inventory.get',return_value=self.reply(payload)) as net:
            assets,descriptions=load_inventory_pages(ID,api_key=self.KEY)
        self.assertEqual(len(assets),1)
        self.assertIn('IEconService',net.call_args.args[0])
        self.assertNotIn('steamcommunity.com',net.call_args.args[0])

    def test_bad_key_format_is_rejected_before_any_request(self):
        from market import MarketError
        from steam_inventory import load_inventory_api
        with patch('steam_inventory.get') as net:
            with self.assertRaises(MarketError):
                load_inventory_api(ID,'zu kurz')
        net.assert_not_called()

    def test_api_failure_falls_back_to_the_community_page_and_reports_both(self):
        from market import MarketError
        error=MarketError('x'); error.status=403
        with patch('steam_inventory.get',side_effect=error):
            with self.assertRaises(MarketError) as raised:
                load_inventory_pages(ID,api_key=self.KEY)
        text=str(raised.exception)
        self.assertIn('Steam-Web-API',text)
        self.assertIn('Steam-Inventar nicht erreichbar',text)
        self.assertNotIn(self.KEY,text)

    def test_null_answer_is_treated_as_ip_limit_and_pauses_steam(self):
        import throttle
        from market import MarketError
        throttle.reset()
        with patch('steam_inventory.get',return_value=self.reply(None)):
            with self.assertRaises(MarketError) as raised:
                load_inventory_pages(ID)
        self.assertIn('null',str(raised.exception))
        self.assertIn('steamcommunity.com',throttle.paused_hosts())
        throttle.reset()
