import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from decimal import Decimal
from unittest.mock import patch
from market import Listing,MarketError
from profit_scanner import ScanSettings,find_opportunities,revalidate,candidate_items

ITEM={"name":"Non-Craftable Tour of Duty Ticket","sku":"725;6;uncraftable"}


def offer(side,metal,source="everyday.tf",seller="seller",stock=3,keys=0,updated=None,steamid=""):
    return Listing(side,{"keys":keys,"metal":metal},seller,source,
                   f"https://{source}/{seller}/{side}",steamid=steamid,stock=stock,updated=updated)


class ProfitTests(unittest.TestCase):
    def settings(self,**kwargs):
        return ScanSettings(Decimal(900),**kwargs)

    def test_requires_real_both_sides_confirmed_stock_and_budget(self):
        ask=offer('sell',30)
        bid=offer('buy',34,'STN.Trading','buyer',stock=2)
        deals=find_opportunities(ITEM,[ask,bid],660,675,self.settings())
        self.assertEqual(len(deals),1)
        self.assertEqual(deals[0].profit_scrap,Decimal(34))
        self.assertEqual(deals[0].max_quantity,2)
        for bad in [offer('buy',34,'STN.Trading','buyer',stock=0),offer('buy',34,'STN.Trading','buyer',stock=None)]:
            self.assertEqual(find_opportunities(ITEM,[ask,bad],660,675,self.settings()),[])
        self.assertEqual(find_opportunities(ITEM,[ask],660,675,self.settings()),[])
        self.assertEqual(find_opportunities(ITEM,[ask,bid],660,675,ScanSettings(Decimal(200))),[])

    def test_excludes_same_counterparty_even_on_another_market(self):
        ask=offer('sell',1,steamid='76561199100000000')
        bid=offer('buy',9,'STN.Trading','different label',steamid='76561199100000000')
        self.assertEqual(find_opportunities(ITEM,[ask,bid],660,675,self.settings()),[])

    def test_key_conversion_spread_prevents_phantom_profit(self):
        ask=offer('sell',74)
        bid=offer('buy',0,'STN.Trading','buyer',keys=1)
        self.assertEqual(find_opportunities(ITEM,[ask,bid],660,675,self.settings()),[])
        ask=offer('sell',5,keys=1)
        bid=offer('buy',7,'STN.Trading','buyer',keys=1)
        deals=find_opportunities(ITEM,[ask,bid],660,675,self.settings(min_roi=Decimal(0)))
        self.assertEqual(deals[0].profit_scrap,16)

    def test_fractional_keys_and_invalid_values_are_not_executable_offers(self):
        ask=offer('sell',1)
        for bid in [offer('buy',0,'STN.Trading','buyer',keys=.5),
                    offer('buy',float('nan'),'STN.Trading','buyer'),
                    offer('buy',-1,'STN.Trading','buyer',keys=1)]:
            self.assertEqual(find_opportunities(ITEM,[ask,bid],660,675,self.settings()),[])

    def test_stale_listings_are_excluded_but_live_pages_without_timestamp_can_qualify(self):
        ask=offer('sell',1,updated=1)
        bid=offer('buy',5,'STN.Trading','buyer')
        self.assertEqual(find_opportunities(ITEM,[ask,bid],660,675,self.settings(),now=400000),[])
        self.assertTrue(find_opportunities(ITEM,[offer('sell',1),bid],660,675,self.settings()))

    def test_candidate_budget_is_only_a_prefilter_not_a_reference_as_trade(self):
        record=dict(ITEM,buy={"metal":30},sell={"metal":40},time=100)
        self.assertEqual(candidate_items([record],'Alle Kategorien',Decimal(900),675)[0]['sku'],ITEM['sku'])
        self.assertEqual(candidate_items([record],'Unusuals',Decimal(900),675),[])
        self.assertEqual(find_opportunities(ITEM,[],660,675,self.settings()),[])

    @patch('profit_scanner.collect_listings')
    @patch('profit_scanner.reference_price',return_value={"buy":{"metal":73.33},"sell":{"metal":75}})
    def test_revalidation_blocks_a_disappeared_or_changed_exit(self,key,collect):
        ask=offer('sell',30)
        bid=offer('buy',34,'STN.Trading','buyer')
        deal=find_opportunities(ITEM,[ask,bid],660,675,self.settings())[0]
        collect.return_value=([ask,bid],[],[])
        self.assertEqual(revalidate(deal,self.settings()).sku,ITEM['sku'])
        collect.return_value=([ask,offer('buy',31,'STN.Trading','buyer')],[],[])
        with self.assertRaises(MarketError):revalidate(deal,self.settings())


if __name__=='__main__':unittest.main()
