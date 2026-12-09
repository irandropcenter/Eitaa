import os, sys, traceback

print("python:", sys.version)
print("cwd:", os.getcwd())
print("=" * 50)

# --- 1) browser haa ---
cands = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
]
found = None
for p in cands:
    ok = os.path.isfile(p)
    print(f"  [{'OK ' if ok else ' --'}] {p}")
    if ok and not found:
        found = p
print("browser peyda shode:", found)
print("=" * 50)

# --- 2) kharej kardan playwright ---
try:
    from playwright.sync_api import sync_playwright  # noqa: F401  (فقط بررسی در دسترس‌بودن)
    print("playwright: OK")
except Exception:
    print("playwright: KHATA ->")
    traceback.print_exc()
    input("\nBaraye bastan Enter bezanid...")
    raise SystemExit(1)

pdir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright")
if os.path.isdir(pdir):
    print("chromium bundled:", os.listdir(pdir))
else:
    print("chromium bundled: nist (bazi systemha avalin bar download mikonand)")
print("=" * 50)

# --- 3) test kamel-e start (hame chiz ra mesle panel ejra mikonad) ---
sys.path.insert(0, os.getcwd())
try:
    from e2t.browser import BrowserSession
    logs = []
    s = BrowserSession()
    name = s.start(prefer="auto",
                   profile_dir=os.path.join(os.getcwd(), "browser_profile"),
                   log=logs.append)
    print("START: MOVAFFAGH ->", name)
    print("log-haye dakhel shoru:")
    for line in logs:
        print("   |", line)
    try:
        print("url:", s.browser.contexts[0].pages[0].url if s.browser.contexts and s.browser.contexts[0].pages else "(safhehi baz nist)")
    except Exception:
        pass
    s.stop()
    print("(note: paye-e browser baz mimanad; baraye test-e dobare hamin probe kafist.)")
except Exception:
    print("START: NAMOVAFAGH")
    traceback.print_exc()
    print("log-haye jam shode:")
    for line in logs if "logs" in dir() else []:
        print("   |", line)

input("\nBaraye bastan Enter bezanid...")
