"""A dedicated, local browser profile for user-controlled market logins.

No credentials/cookies are copied from the user's everyday browser. All Playwright
objects stay on one worker thread; the Streamlit app only sends commands.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from urllib.parse import urlparse
import atexit

import throttle


SITES = {
    "everyday.tf": ("https://everyday.tf/", "https://everyday.tf/auth/steam"),
    "STN.Trading": ("https://stntrading.eu/", "https://stntrading.eu/login"),
    "scrap.tf": ("https://scrap.tf/", "https://scrap.tf/login"),
    "Crate.tf": ("https://crate.tf/", "https://crate.tf/"),
    "backpack.tf": ("https://backpack.tf/", "https://backpack.tf/"),
    "Quicksell.store": ("https://quicksell.store/", "https://quicksell.store/"),
    "Marketplace.tf": ("https://marketplace.tf/", "https://marketplace.tf/"),
    "Mannco.store": ("https://mannco.store/", "https://mannco.store/"),
}


# Where Chrome and Edge install on Windows: for all users (64 and 32 bit) or only for the current user.
BROWSERS = {
    "chrome": ("Google/Chrome/Application/chrome.exe",),
    "msedge": ("Microsoft/Edge/Application/msedge.exe",),
}


def installed(channel):
    roots = [os.getenv(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    return any(Path(root, relative).exists() for root in roots if root for relative in BROWSERS[channel])


def allowed_url(site, url):
    parsed=urlparse(url)
    if site not in SITES or parsed.scheme!="https" or parsed.username or parsed.password:
        return False
    host=parsed.hostname or ""
    own=urlparse(SITES[site][0]).hostname
    return host in (own,"www."+own) or (host=="steamcommunity.com" and parsed.path=="/tradeoffer/new/")


class TradingBrowser:
    def __init__(self):
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix="market-browser")
        self.context=None
        self.playwright=None
        self.pages={}
        self.read_pages={}
        self.revision=0
        atexit.register(self.close)

    def _context(self):
        if self.context is not None:
            try:
                self.context.cookies("https://steamcommunity.com")
                return self.context
            except Exception:
                self.context=None
                self.pages={}
                self.read_pages={}
        from playwright.sync_api import sync_playwright
        if self.playwright is None:
            self.playwright=sync_playwright().start()
        profile=Path(__file__).parent/".market-browser"
        # Installed channels first; Playwright may still find a browser in a place not listed here.
        ordered=[name for name in BROWSERS if installed(name)]+[name for name in BROWSERS if not installed(name)]
        failure=None
        for channel in ordered:
            try:
                self.context=self.playwright.chromium.launch_persistent_context(
                    str(profile),channel=channel,headless=False,no_viewport=True)
                return self.context
            except Exception as exc:
                failure=failure or exc
        raise RuntimeError("Chrome oder Edge ist für den Handelsbrowser erforderlich.") from failure

    def _open(self,site,url):
        if not allowed_url(site,url):
            raise ValueError("Nur die Original-Marktplätze und Steam-Handelslinks können geöffnet werden.")
        context=self._context()
        page=self.pages.get(site)
        if page is None or page.is_closed():
            page=context.new_page()
            self.pages[site]=page
        if page.url!=url:
            try:
                page.goto(url,wait_until="domcontentloaded",timeout=20000)
            except Exception:
                # The user can finish slow logins/challenges in the visible tab.
                pass
        page.bring_to_front()
        self.revision+=1

    def open(self,site,url=None,login=False):
        target=SITES[site][1 if login else 0] if url is None else url
        self.worker.submit(self._open,site,target).result(timeout=30)

    def _status(self,site):
        page=self.pages.get(site)
        if page is None or page.is_closed():
            return "Nicht geöffnet"
        host=urlparse(page.url).hostname or ""
        if host in ("steamcommunity.com","store.steampowered.com") and "/tradeoffer/" not in page.url:
            return "Steam-Anmeldung abschließen"
        if host not in (urlparse(SITES[site][0]).hostname,"www."+urlparse(SITES[site][0]).hostname):
            return "Anmeldung auf Originalseite prüfen"
        try:
            logout=page.locator('a[href*="logout"],a[href*="signout"],form[action*="logout"]')
            if logout.count()>0:
                return "Angemeldet"
        except Exception:
            pass
        return "Im Browser geöffnet · Anmeldung prüfen"

    def statuses(self):
        if self.context is None:
            return {}
        return self.worker.submit(lambda:{site:self._status(site) for site in SITES}).result(timeout=10)

    def _snapshot(self,site,url):
        if self._status(site)!="Angemeldet":
            return None
        if not allowed_url(site,url) or urlparse(url).hostname=="steamcommunity.com":
            return None
        page=self.read_pages.get(site)
        if page is None or page.is_closed():
            page=self.context.new_page()
            self.read_pages[site]=page
        host=throttle.host_of(url)
        throttle.pace(host)  # shares spacing and cooldown with the plain requests
        response=page.goto(url,wait_until="domcontentloaded",timeout=15000)
        if response is not None:
            throttle.report(host,response.status,response.headers.get("retry-after"))
            if response.status>=400:
                return None
        if urlparse(page.url).hostname!=urlparse(SITES[site][0]).hostname:
            return None
        # Never inspect Steam sign-in forms or submit any trade/login form.
        page.wait_for_load_state("load",timeout=10000)
        return page.content()

    def snapshot(self,site,url):
        if self.context is None:
            return None
        host=throttle.host_of(url)
        key=("snapshot",url)
        hit=throttle.cached(host,key)
        if hit is not None:
            return hit
        try:
            html=self.worker.submit(self._snapshot,site,url).result(timeout=60)
        except Exception:
            return None
        throttle.store(host,key,html)
        return html

    def _open_steam_inventory(self,steamid):
        import re
        if not re.fullmatch(r"7656119\d{10}",steamid):raise ValueError("Ungültige SteamID64")
        context=self._context()
        page=self.pages.get("Steam-Inventar")
        if page is None or page.is_closed():
            page=context.new_page()
            self.pages["Steam-Inventar"]=page
        page.goto(f"https://steamcommunity.com/profiles/{steamid}/inventory/",wait_until="domcontentloaded",timeout=20000)
        page.bring_to_front()
        self.revision+=1

    def open_steam_inventory(self,steamid):
        self.worker.submit(self._open_steam_inventory,steamid).result(timeout=30)

    def _inventory_json(self,steamid,params):
        import re
        if self.context is None or not re.fullmatch(r"7656119\d{10}",steamid):return None
        throttle.pace("steamcommunity.com")
        response=self.context.request.get(f"https://steamcommunity.com/inventory/{steamid}/440/2",
                                          params=params,timeout=15000)
        throttle.report("steamcommunity.com",response.status,response.headers.get("retry-after"))
        if not response.ok:return None
        data=response.json()
        return data if isinstance(data,dict) and data.get('success') in (True,1) else None

    def inventory_json(self,steamid,params):
        if self.context is None:return None
        key=("inventory",steamid,tuple(sorted(params.items())))
        hit=throttle.cached("steamcommunity.com",key)
        if hit is not None:return hit
        try:data=self.worker.submit(self._inventory_json,steamid,params).result(timeout=20)
        except Exception:return None
        throttle.store("steamcommunity.com",key,data)
        return data

    def _close(self):
        if self.context is not None:
            try:self.context.close()
            except Exception:pass
        if self.playwright is not None:
            try:self.playwright.stop()
            except Exception:pass
        self.context=None
        self.playwright=None
        self.pages={}
        self.read_pages={}
        self.revision+=1

    def close(self):
        try:self.worker.submit(self._close).result(timeout=8)
        except Exception:pass
