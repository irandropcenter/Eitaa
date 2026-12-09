# -*- coding: utf-8 -*-
"""کنترل مرورگر واقعی ویندوز (کروم/اج/بریو) از طریق CDP — بدون API تلگرام/ایتا.

مرورگر با پروفایلِ اختصاصی برنامه باز می‌شود (login تلگرام یک‌بار ذخیره می‌ماند)
و Playwright فقط «دستیار» همان پنجره است؛ سایت‌ها کاربرِ عادی را می‌بینند.
"""
import os
import socket
import subprocess
import time
from pathlib import Path

DEBUG_PORT = 9222
_CONNECT_URL = f"http://127.0.0.1:{DEBUG_PORT}"


def _candidate_paths():
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    return {
        "chrome": [
            Path(pf) / "Google/Chrome/Application/chrome.exe",
            Path(pf86) / "Google/Chrome/Application/chrome.exe",
            Path(local) / "Google/Chrome/Application/chrome.exe",
        ],
        "edge": [
            Path(pf86) / "Microsoft/Edge/Application/msedge.exe",
            Path(pf) / "Microsoft/Edge/Application/msedge.exe",
        ],
        "brave": [
            Path(pf86) / "BraveSoftware/Brave-Browser/Application/brave.exe",
            Path(pf) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        ],
        "chromium": [
            Path(pf) / "Chromium/Application/chrome.exe",
            Path(local) / "Chromium/Application/chrome.exe",
        ],
    }


def find_browser(prefer: str = "auto", bundled: bool = True, log=print):
    """اولین مرورگر نصب‌شده را پیدا می‌کند. خروجی: (نام، مسیر) یا None.

    اگر هیچ مرورگری نصب نباشد (bundled=True) از نسخهٔ همراه Playwright
    استفاده می‌کند و در صورت نیاز دانلودش می‌کند.
    """
    cands = _candidate_paths()
    if prefer != "auto" and prefer in cands:
        for p in cands[prefer]:
            if p.exists():
                return prefer, p
        log(f"⚠ {prefer} پیدا نشد — جستجوی مرورگرهای دیگر …")
    order = ["chrome", "edge", "brave", "chromium"]
    for name in order:
        for p in cands[name]:
            if p.exists():
                return name, p
    if not bundled:
        return None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if not (exe and Path(exe).exists()):
            log("⬇ هیچ مرورگری نصب نیست — دانلود مرورگر همراه Playwright (یک‌بار) …")
            import subprocess as _sp
            import sys as _sys
            _sp.run([_sys.executable, "-m", "playwright", "install", "chromium"],
                    check=True, timeout=1800)
            with sync_playwright() as pw:
                exe = pw.chromium.executable_path
        if exe and Path(exe).exists():
            log("🌐 از مرورگرِ همراه Playwright استفاده می‌شود.")
            return "playwright", Path(exe)
    except Exception as e:
        log(f"⚠ مرورگر پشتیبان در دسترس نیست: {e}")
    return None


def port_open(port=DEBUG_PORT, host="127.0.0.1", timeout=0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class BrowserSession:
    """اتصال Playwright به مرورگر واقعی روی پورت دیباگ."""

    def __init__(self):
        self._pw = None
        self._browser = None
        self._proc = None
        self.browser_name = None
        self.launched_by_me = False

    # ---------- lifecycle ----------
    def start(self, prefer="auto", profile_dir=None, log=print) -> str:
        if self._browser:
            return self.browser_name
        log("▶ راه‌اندازی Playwright …")
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        log("✓ Playwright آماده است.")

        if port_open():
            log(f"✓ مرورگرِ در حال اجرا روی پورت {DEBUG_PORT} پیدا شد — متصل می‌شوم.")
            self._connect()
            self.browser_name = self.browser_name or "browser"
            return self.browser_name

        found = find_browser(prefer)
        if not found:
            raise RuntimeError(
                "هیچ مرورگر کرومیومی پیدا نشد! Chrome یا Edge یا Brave را نصب کنید."
            )
        self.browser_name, exe = found

        env_profile = (os.environ.get("E2T_PROFILE") or "").strip()
        if profile_dir:
            profile = Path(profile_dir)
        elif env_profile:
            profile = Path(env_profile)
        else:
            from .config import BROWSER_PROFILE_DIR
            profile = BROWSER_PROFILE_DIR
        profile.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(exe),
            f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "about:blank",
        ]
        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        log(f"▶ اجرای {self.browser_name}: {exe}")
        self._proc = subprocess.Popen(cmd, creationflags=flags)

        log(f"▶ منتظر باز شدن پورت {DEBUG_PORT} (تا ۴۵ ثانیه) …")
        deadline = time.time() + 45
        while time.time() < deadline:
            if port_open():
                break
            time.sleep(0.4)
        else:
            raise RuntimeError("پورت دیباگ مرورگر باز نشد. مرورگرهای باز را ببندید و دوباره تلاش کنید.")
        self.launched_by_me = True
        self._connect()
        log("✓ اتصال به مرورگر برقرار شد.")
        return self.browser_name

    def _connect(self):
        self._browser = self._pw.chromium.connect_over_cdp(_CONNECT_URL, timeout=60000)

    def stop(self, close_browser=False):
        """قطع اتصال. برای connect_over_cdp، فقط اتصال قطع می‌شود و مرورگر باز می‌ماند."""
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._browser = None
        self._pw = None

    # ---------- accessors ----------
    @property
    def browser(self):
        if not self._browser:
            raise RuntimeError("مرورگر متصل نیست — اول «اتصال به مرورگر» را اجرا کنید.")
        return self._browser

    @property
    def context(self):
        b = self.browser
        if b.contexts:
            return b.contexts[0]
        return b.new_context()

    @property
    def request(self):
        """درخواست‌های HTTP از داخل مرورگر (همان کوکی/نشست کاربر)."""
        return self.context.request

    def find_page(self, prefix: str):
        return next(iter(self.find_pages(prefix)), None)

    def find_pages(self, prefix: str):
        out = []
        for ctx in self.browser.contexts:
            for p in ctx.pages:
                try:
                    if p.url.startswith(prefix):
                        out.append(p)
                except Exception:
                    continue
        return out

    def new_page(self, url, wait="domcontentloaded", timeout=60000):
        page = self.context.new_page()
        page.goto(url, wait_until=wait, timeout=timeout)
        return page
