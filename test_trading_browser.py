import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from unittest.mock import Mock,patch
import trading_browser
from trading_browser import allowed_url,TradingBrowser,SITES
from marketplaces import market_html


class BrowserTests(unittest.TestCase):
    def test_only_selected_market_or_steam_trade_is_allowed(self):
        self.assertTrue(allowed_url('scrap.tf','https://scrap.tf/login'))
        self.assertTrue(allowed_url('everyday.tf','https://steamcommunity.com/tradeoffer/new/?partner=1&token=x'))
        for bad in ['http://scrap.tf/login','https://scrap.tf.evil.example/login','https://stntrading.eu/login',
                    'https://user:pass' + '@' + 'scrap.tf/login','https://steamcommunity.com/openid/login']:
            self.assertFalse(allowed_url('scrap.tf',bad))

    def test_no_browser_is_launched_without_user_action(self):
        browser=TradingBrowser()
        self.assertEqual(browser.statuses(),{})
        self.assertIsNone(browser.snapshot('scrap.tf','https://scrap.tf/items'))
        self.assertIsNone(browser.context)
        browser.close()

    @patch('marketplaces.get')
    def test_authenticated_snapshot_is_used_without_anonymous_request(self,get):
        browser=Mock()
        browser.snapshot.return_value='<html>authenticated market data</html>'
        self.assertEqual(market_html('STN.Trading','https://stntrading.eu/item/tf2/Test',browser),
                         '<html>authenticated market data</html>')
        get.assert_not_called()

    def test_every_registered_market_has_own_original_login_destination(self):
        self.assertEqual(len(SITES),8)
        for site,(home,login) in SITES.items():
            self.assertTrue(allowed_url(site,home))
            self.assertTrue(allowed_url(site,login))

    def test_chrome_is_found_in_every_windows_install_location(self):
        import tempfile,os
        with tempfile.TemporaryDirectory() as root:
            exe=os.path.join(root,'Google','Chrome','Application','chrome.exe')
            os.makedirs(os.path.dirname(exe));open(exe,'w').close()
            for var in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'):
                env={k:'' for k in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA')}
                env[var]=root
                with patch.dict(os.environ,env):
                    self.assertTrue(trading_browser.installed('chrome'),var)
                    self.assertFalse(trading_browser.installed('msedge'),var)


if __name__=='__main__':unittest.main()
