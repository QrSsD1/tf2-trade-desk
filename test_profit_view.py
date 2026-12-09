import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from test_notify import chimes
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from market import Listing

ITEM={"name":"Non-Craftable Tour of Duty Ticket","sku":"725;6;uncraftable",
      "buy":{"keys":0,"metal":30},"sell":{"keys":0,"metal":35},"time":1796760000}
KEY={"buy":{"keys":0,"metal":73.33},"sell":{"keys":0,"metal":75}}


class ProfitViewTests(unittest.TestCase):
    @patch('profit_view.reference_catalog',return_value=[ITEM])
    @patch('profit_view.reference_price',return_value=KEY)
    @patch('profit_scanner.collect_listings')
    def test_scanner_displays_matched_purchase_and_resale_actions(self,collect,key,catalog):
        collect.return_value=([
            Listing('sell',{'metal':30},'Seller','everyday.tf','https://everyday.tf/item/131',stock=3),
            Listing('buy',{'metal':34},'Buyer','STN.Trading','https://stntrading.eu/item/tf2/test',stock=2)
        ],[],[])
        app=AppTest.from_file(str(Path(__file__).with_name('app.py')),default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Profit-Scanner').run()
        app.radio(key='profit_mode').set_value('Schnellscan (Auswahl)').run()
        next(b for b in app.button if b.label=='Profit-Chancen suchen').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(m.label=='Gefundene Angebotspaare' and m.value=='1' for m in app.metric))
        self.assertEqual(len(chimes(app)),1)  # finished-scan sound
        self.assertTrue(any(b.label=='Kaufangebot öffnen' for b in app.button))
        self.assertTrue(any(b.label=='Verkaufsangebot öffnen' for b in app.button))
        self.assertTrue(any(b.label=='Beide Angebote neu prüfen' for b in app.button))
        self.assertFalse(next(b for b in app.button if b.label=='Nächste Items prüfen').disabled)


if __name__=='__main__':unittest.main()
