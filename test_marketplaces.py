import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from unittest.mock import patch

from market import Listing, MarketError, collect_listings
from marketplaces import parse_stn, parse_scrap, parse_crate, ManualSearch


class MarketplaceTests(unittest.TestCase):
    def test_stn_zero_stock_is_not_a_purchase_offer(self):
        html='''<h1>Unusual Sapped Splitting Headache</h1>
        <div><p>Sell it for:</p><p><b>6 keys, 67.44 ref</b></p><p>We can buy 1 more</p></div>
        <div><p>Buy it for:</p><p><b>9 keys</b></p><p>0 in Stock</p></div>'''
        offers=parse_stn(html,'Sapped Splitting Headache','31390;5;u295','https://stntrading.eu/item/tf2/test')
        self.assertEqual(len(offers),1)
        self.assertEqual(offers[0].side,'buy')
        self.assertEqual(offers[0].price,{'keys':6.0,'metal':67.44})
        self.assertEqual(parse_stn(html,'Green Energy Splitting Headache','31390;5;u9','url'),[])

    def test_scrap_price_table_uses_capacity_and_exact_craftability(self):
        html='''<table><tr data-defindex="725" data-quality="6"><td><img></td>
        <td>Non-Craftable Tour of Duty Ticket</td><td>36 refined</td><td>34.55 refined</td>
        <td><div title="54/250">54</div></td></tr></table>'''
        offers=parse_scrap(html,'Non-Craftable Tour of Duty Ticket','725;6;uncraftable')
        self.assertEqual([(o.side,o.stock) for o in offers],[('sell',54),('buy',196)])
        with self.assertRaises(ManualSearch):
            parse_scrap(html,'Tour of Duty Ticket','725;6')

    def test_crate_ignores_related_item_prices_and_zero_stock(self):
        html='''<h1>Non-Craftable Tour of Duty Ticket</h1>
        <p>Sell it for 32.77 ref We can buy 300 more Sell Buy it for 34.77 ref Stock: 0 Out of stock</p>
        <p>More items Name Tag Buy 17.00 ref Sell 16.88 ref 100 in stock</p>'''
        offers=parse_crate(html,'Non-Craftable Tour of Duty Ticket','725;6;uncraftable','url')
        self.assertEqual(len(offers),1)
        self.assertEqual(offers[0].side,'buy')
        self.assertEqual(offers[0].price['metal'],32.77)

    @patch('marketplaces.crate_listings',side_effect=MarketError('unreachable'))
    @patch('marketplaces.scrap_listings',side_effect=ManualSearch('sign in'))
    @patch('marketplaces.stn_listings')
    @patch('market.everyday_listings',return_value=[])
    def test_source_failure_keeps_other_markets_and_reports_coverage(self,everyday,stn,scrap,crate):
        offer=Listing('buy',{'keys':6,'metal':67.44},'STN.Trading','STN.Trading','https://stntrading.eu')
        stn.return_value=[offer]
        offers,errors,reports=collect_listings('Sapped Splitting Headache','31390;5;u295')
        self.assertEqual(offers,[offer])
        self.assertEqual(len(errors),1)
        self.assertEqual({r.source:r.state for r in reports},
                         {'backpack.tf':'Token erforderlich','everyday.tf':'Abgefragt','STN.Trading':'Abgefragt',
                          'scrap.tf':'Manuell prüfen','Crate.tf':'Nicht erreichbar'})



class PaintCanTests(unittest.TestCase):
    def test_scrap_price_table_stock_is_not_trusted_for_paint_cans(self):
        html='''<table><tr data-defindex="5039" data-quality="6"><td><img></td>
        <td>An Extraordinary Abundance of Tinge</td><td>1 key, 33.33 refined</td><td>1 key, 25 refined</td>
        <td><div title="1/25">1</div></td></tr></table>'''
        with self.assertRaises(ManualSearch):
            parse_scrap(html,'An Extraordinary Abundance of Tinge','5039;6')


if __name__=='__main__':
    unittest.main()
