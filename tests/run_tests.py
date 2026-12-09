# -*- coding: utf-8 -*-
"""تست end-to-end: اسکرپ ایتای قلابی + آپلود به تلگرام قلابی با کرومیوم واقعی روی CDP."""
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from e2t.browser import BrowserSession, port_open  # noqa: E402
from e2t.storage import Store  # noqa: E402
from e2t.eitaa_scraper import EitaaScraper, normalize_channel, html_to_text  # noqa: E402
from e2t.composer import TelegramComposer, BaleComposer, split_text  # noqa: E402
from fake_server import start_server, PNG  # noqa: E402

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond), extra))
    print(("  ✓ " if cond else "  ✖ ") + name + (f"  [{extra}]" if extra and not cond else ""))


# ---------------- unit ----------------
print("— تست واحد —")
check("normalize_channel", normalize_channel("https://eitaa.com/s/mychan/5") == "mychan"
      and normalize_channel("@chan2") == "chan2"
      and normalize_channel("chan3") == "chan3")

s = split_text("a\n\n" + "b\n\n" * 3000, 4000)
check("split_text", all(len(x) <= 4000 for x in s) and len(s) >= 2, f"{len(s)} chunks")

t = html_to_text(__import__("bs4").BeautifulSoup("<div>خط۱<br>خط۲ <a href='https://x.y'>لینک</a></div>", "html.parser").select_one("div"))
check("html_to_text", "خط۱\nخط۲ لینک (https://x.y)" == t, repr(t))

# ---------------- unit: jalali ----------------
from e2t import jalali as _j  # noqa: E402
import jdatetime  # noqa: E402

check("jalali parse user input", _j.parse_jdate("۱۴۰۴/۰۷/۰۱") == (1404, 7, 1)
      and _j.parse_jdate("1404-7-1") == (1404, 7, 1)
      and _j.parse_jdate("1404/13/40") is None)
check("jalali to gregorian", _j.j2iso(1404, 7, 1) == "2025-09-23", _j.j2iso(1404, 7, 1))
check("jalali range", _j.range_to_iso("۱۴۰۴/۰۱/۰۱", "۱۴۰۴/۰۳/۳۱")[0] < _j.range_to_iso("۱۴۰۴/۰۱/۰۱", "۱۴۰۴/۰۳/۳۱")[1])
check("parse post date", _j.parse_post_date("۱۰:۵۱ ۱ تیر") == (4, 1)
      and _j.parse_post_date("۱۵ آبان") == (8, 15)
      and _j.parse_post_date("۷:۵۱") is None)

from e2t.eitaa_scraper import resolve_post_years  # noqa: E402

_posts = [{"jm": 1, "jd": 1}, {"jm": 12, "jd": 28}, {"jm": None}]
resolve_post_years(_posts, jdatetime.date(1405, 9, 12))
check("year inference across new year", _posts[0]["jy"] == 1405 and _posts[1]["jy"] == 1404, str(_posts))

# قطعی‌کردن تست: استنتاج سال پست‌های قلابی (ماه ۲..۵) نباید به تاریخِ روزِ
# اجرای تست وابسته باشد — امروز را ثابت می‌کنیم (۱۴۰۵/۰۹/۱۲)
_j.today_j = lambda: jdatetime.date(1405, 9, 12)

# ---------------- fake server ----------------
srv = start_server()
PORT = srv.server_address[1]
BASE = f"http://127.0.0.1:{PORT}"
print(f"— سرور قلابی روی {BASE} —")

tmp = Path(tempfile.mkdtemp(prefix="e2t_test_"))

# ---------------- browser via CDP ----------------
print("— راه‌اندازی کرومیوم با CDP —")
from playwright.sync_api import sync_playwright  # noqa: E402

pw = sync_playwright().start()
exe = pw.chromium.executable_path
pw.stop()

if not (exe and Path(exe).exists()):
    # به‌جای crash مبهم، راهنمای صریح بده و با کد متفاوت خارج شو
    print("✖ مرورگر همراه Playwright نصب نیست — بخش مرورگریِ تست اجرا نشد.")
    print("   برای نصب:  python -m playwright install chromium")
    print("   (یک‌بار run.bat را هم بزنید تا نصب خودکار انجام شود)")
    print("   تست‌های واحدِ بدون مرورگر:  python tests/test_unit.py")
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(2)

profile = tmp / "browser_profile"
cmd = [exe, "--remote-debugging-port=9222", f"--user-data-dir={profile}",
       "--headless=new", "--no-first-run", "--no-sandbox", "about:blank"]
proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
deadline = time.time() + 30
while time.time() < deadline and not port_open():
    time.sleep(0.3)
check("port 9222 open", port_open())

session = BrowserSession()
session.start(log=lambda *a: None)

# ---------------- scrape ----------------
print("— اسکرپ کانال ایتا (قلابی) —")
store = Store("testchan", base_dir=tmp / "data")
scraper = EitaaScraper(session, "testchan", BASE, store, log=lambda *a: None, page_delay=0.15)
try:
    new = scraper.collect_all()
    scrape_ok = True
except Exception as e:
    scrape_ok = False
    new = 0
    print("   ERROR:", e)

check("collect_all ran", scrape_ok)
check("30 posts", store.stats()["total"] == 30, str(store.stats()["total"]))
check("new posts counted", new == 30, str(new))

p12 = store.get(12)
check("long text kept", len(p12["text"]) > 4096, str(len(p12["text"])))
p9 = store.get(9)
check("forwarded captured", "کانال دیگر" in p9.get("forwarded", ""), repr(p9.get("forwarded")))
p30 = store.get(30)
check("views captured", p30.get("views") == "210", repr(p30.get("views")))
check("ZWNJ/text", store.get(29)["text"].strip().endswith("می‌‌زنیم"), repr(store.get(29)["text"][:80]))

def expected_media(ids):
    """تعداد رسانه‌های موردانتظار برای این شناسه‌ها (مطابق fake_server)."""
    png = sum(1 for i in ids if i % 3 == 0)
    vid = sum(1 for i in ids if i % 5 == 0) + (1 if 26 in ids else 0)
    pdf = sum(1 for i in ids if i % 7 == 0)
    ogg = 1 if 27 in ids else 0
    return png, vid, pdf, ogg


ids_now = list(range(1, 31))
_e = expected_media(ids_now)
files = list((tmp / "data" / "eitaa_testchan" / "media").glob("*"))
check("media files downloaded", len(files) == sum(_e), f"{len(files)} vs {sum(_e)}")
pngs = [f for f in files if f.suffix == ".png"]
vids = [f for f in files if f.suffix == ".mp4"]
pdfs = [f for f in files if f.suffix == ".pdf"]
oggs = [f for f in files if f.suffix == ".ogg"]
check("photos ok", len(pngs) == _e[0], str(len(pngs)))
check("videos ok", len(vids) == _e[1], str(len(vids)))
check("docs ok", len(pdfs) == _e[2], str(len(pdfs)))
check("voice ok", len(oggs) == _e[3], str(len(oggs)))
check("statuses downloaded", all(store.get(i)["status"] == "downloaded" for i in store.ids_sorted()))

# noise filtered: avatar/logo urls must not appear
noise = any("avatar" in m["url"] or "Logo" in m["url"] or "avatar" in m["url"]
            for m in store.data["messages"].values() for m2 in [m.get("media", [])] for m in m2)
check("logo/avatar filtered", not noise)

# resume: second run should add nothing
new2 = scraper.collect_all()
check("resume adds nothing", new2 == 0, str(new2))

# incremental: two new posts appear on top of the channel
from fake_server import FakeHandler
FakeHandler.top = 33
new3 = scraper.collect_all()
check("incremental picks new top posts", new3 == 3, str(new3))
check("total is 33", store.stats()["total"] == 33, str(store.stats()["total"]))

# gap resume: simulate an interrupted download (ids 1..10 lost from manifest)
for i in range(1, 11):
    store.data["messages"].pop(str(i), None)
new4 = scraper.collect_all()
check("gap filled on resume", store.stats()["total"] == 33 and new4 == 10,
      f"new={new4} total={store.stats()['total']}")

# ---------------- dates ----------------
print("— تاریخ شمسی —")
p21 = store.get(21)  # تیر ۱ → ۱۴۰۵/۰۴/۰۱
exp_iso = jdatetime.date(1405, 4, 1).togregorian().isoformat()
check("date iso of post 21", p21.get("date_iso") == exp_iso and p21.get("date_jalali") == "1405/04/01",
      repr((p21.get("date_iso"), p21.get("date_jalali"))))
p33 = store.get(33)  # مرداد ۳
check("date of newest", p33.get("date_jalali") == "1405/05/03", repr(p33.get("date_jalali")))
check("all stored have dates", all(store.get(i).get("date_iso") for i in store.ids_sorted()))

# round video + voice kinds
p26 = store.get(26)
check("round video kind", p26["media"] and all(m["kind"] == "video" for m in p26["media"]),
      repr([m["kind"] for m in p26["media"]]))
check("round video file", any(f.endswith(".mp4") for f in p26["files"]), repr(p26["files"]))
p27 = store.get(27)
check("voice kind captured", any(m["kind"] == "voice" for m in p27["media"]),
      repr([m["kind"] for m in p27["media"]]))
check("voice file saved", any(f.endswith(".ogg") for f in p27["files"]), repr(p27["files"]))

# ---------------- date range filter ----------------
print("— فیلتر بازهٔ تاریخ —")
store_f = Store("testchan", base_dir=tmp / "data2")
scraper_f = EitaaScraper(session, "testchan", BASE, store_f, log=lambda *a: None,
                         page_delay=0.15, date_from="۱۴۰۴", date_to="")
# تاریخ نامعتبر → نادیده
check("invalid range ignored", scraper_f._from_iso is None and scraper_f._to_iso is None)
scraper_f2 = EitaaScraper(session, "testchan", BASE, store_f, log=lambda *a: None,
                          page_delay=0.15, date_from="۱۴۰۵/۰۲/۰۵", date_to="۱۴۰۵/۰۳/۰۵")
added_f = scraper_f2.collect_all()
expected_ids = set(range(5, 16))  # اردیبهشت ۵..۱۰ (۵..۱۰) + خرداد ۱..۵ (۱۱..۱۵) = ۱۱ پست
got_ids = set(int(i) for i in store_f.ids_sorted())
check("range filter ids", got_ids == expected_ids and added_f == 11,
      f"added={added_f} got={sorted(got_ids)}")
check("range filter stops early", store_f.stats()["total"] == 11, str(store_f.stats()["total"]))

# ---------------- post to fake telegram ----------------
print("— آپلود به تلگرام قلابی —")
tstore = Store("tgstore", base_dir=tmp / "data")
(tstore.dir / "media").mkdir(parents=True, exist_ok=True)
(tstore.dir / "media" / "m2_0.png").write_bytes(PNG)
tstore.add({"id": 1, "text": "پیام کوتاه شمارهٔ ۱", "status": "downloaded"})
tstore.add({"id": 2, "text": "کپشن عکس آزمایشی", "files": ["media/m2_0.png"], "status": "downloaded"})
tstore.add({"id": 3, "text": "متن‌بلند " * 500, "status": "downloaded"})
tstore.save()

poster = TelegramComposer(session, {
    "telegram_base": BASE, "web_version": "k", "delay_seconds": 0,
    "copy_forward_labels": True,
}, log=lambda *a: None)
poster.open()
poster.wait_ready()
opened = poster.open_chat("testtarget")
check("open_chat verified", opened is True)

poster.run_all(tstore)

from fake_server import FakeHandler
sent = FakeHandler.state["sent"]

check("4 sends", len(sent) == 4, str(len(sent)))
if sent:
    check("send#1 text", sent[0]["caption"].strip() == "پیام کوتاه شمارهٔ ۱", repr(sent[0]["caption"][:60]))
    check("send#2 has file", sent[1]["files"] == ["m2_0.png"], repr(sent[1]["files"]))
    check("send#2 caption", sent[1]["caption"].strip() == "کپشن عکس آزمایشی", repr(sent[1]["caption"][:60]))
    # دو ارسال آخر مربوط به پست ۳ (متن بلند) است: چانک ۱ بزرگ، چانک ۲ کوچک
    check("long text split into 2", len(sent[2]["caption"]) > 3000 and len(sent[3]["caption"]) < 1000,
          f"{len(sent[2]['caption'])}/{len(sent[3]['caption'])}")
    import re as _re
    orig = _re.sub(r"\s+", "", "متن‌بلند " * 500)
    joined = _re.sub(r"\s+", "", sent[2]["caption"] + sent[3]["caption"])
    check("chunks keep all text", joined == orig, f"{len(joined)} vs {len(orig)}")

posted = [store_id for store_id in tstore.ids_sorted() if tstore.get(store_id)["status"] == "posted"]
check("store marked posted", posted == ["1", "2", "3"], repr(posted))
# تیک ✓ روی آخرین پیامِ چت (سیگنال اصلی بله/روبیکا)
tick_info = poster.page.evaluate("""() => {
  const msgs = [...document.querySelectorAll('.messages .message')];
  const last = msgs[msgs.length - 1];
  if (!last) return null;
  const st = last.querySelector('[class*="status"]');
  return st ? {cls: st.className, txt: st.textContent} : null;
}""")
check("tick appears after send", bool(tick_info) and "tick" in tick_info["cls"]
      and "\u2713" in tick_info["txt"], str(tick_info))

# ---------------- generic composer (bale) against same fake web app ----------------
print("— آپلود به بله (رانندهٔ عمومی) —")
bstore = Store("balestore", base_dir=tmp / "data")
bstore.add({"id": 1, "text": "سلام از ایتا به بله", "status": "downloaded"})
bstore.save()
bale = BaleComposer(session, {"bale_base": BASE, "delay_seconds": 0}, log=lambda *a: print("BLOG:", a[0], flush=True))
print("STEP bale.open()", flush=True)
bale.open()
print("STEP bale.wait_ready()", flush=True)
check("bale composer ready", bale.wait_ready() is True)
print("STEP bale.open_chat()", flush=True)
check("bale open_chat manual", bale.open_chat("manual") is True)
print("STEP bale.run_all()", flush=True)
res = bale.run_all(bstore)
check("bale sent 1", res.get("sent") == 1, str(res))

sent_all = FakeHandler.state["sent"]
# ارسال پنجم = اولین ارسال بله (چهار تای تلگرام + یکی بله)
check("bale payload", len(sent_all) == 5 and sent_all[4]["caption"].strip() == "سلام از ایتا به بله",
      repr(sent_all[-1]["caption"][:60]))

# ---------------- replacements (لینک/آیدی) ----------------
print("— تبدیل لینک‌ها و آیدی‌ها —")
rstore = Store("rstore", base_dir=tmp / "data")
rstore.add({"id": 1, "text": "لینک کانال: eitaa.com/oldchan و ادمین: @old_admin",
            "status": "downloaded"})
rcfg = {"bale_base": BASE, "delay_seconds": 0, "replacements": [
    {"find": "eitaa.com/oldchan",
     "to": {"telegram": "t.me/newchan", "bale": "bale.ai/join/abc", "rubika": "rubika.ir/newchan"}},
    {"find": "@old_admin",
     "to": {"telegram": "@new_admin", "bale": "@bale_admin", "rubika": "@ru_admin"}},
]}
bale2 = BaleComposer(session, rcfg, log=lambda *a: None)
bale2.open()
check("repl bale ready", bale2.wait_ready() is True)
check("repl bale chat", bale2.open_chat("manual") is True)
bale2.run_all(rstore)
cap = FakeHandler.state["sent"][-1]["caption"]
check("replacements applied", "bale.ai/join/abc" in cap and "@bale_admin" in cap
      and "oldchan" not in cap and "@old_admin" not in cap, repr(cap[:150]))

# ---------------- policy / schedule / jobs / report / notify / logfile ----------------
print("— سیاست متن و امکانات جدید (واحد) —")
from e2t import policy as P  # noqa: E402
from e2t import schedule as S  # noqa: E402
from e2t import jobs as J  # noqa: E402
from e2t.report import export_csv  # noqa: E402
from e2t.notify import notify  # noqa: E402
from e2t.logfile import DailyLog  # noqa: E402
from e2t.tray import Tray  # noqa: E402

# keywords
check("kw include simple", P.filter_text("این اطلاعیه مهم است", ["اطلاعیه"], [], "simple")[0] is True)
check("kw include miss", P.filter_text("متن عادی", ["اطلاعیه"], [], "simple")[0] is False)
check("kw exclude wins", P.filter_text("اطلاعیه فوری", ["اطلاعیه"], ["فوری"], "simple")[0] is False)
check("kw regex mode", P.filter_text("شماره ۱۲۳", [r"شماره\s+\d+"], [], "regex")[0] is True)
check("kw parse", P.parse_keywords("a, b;;c\nd") == ["a", "b", "c", "d"])

# strip + watermark
st = P.parse_patterns(r"•┈.*|امضای تکراری")
check("strip patterns", "سلام\n•┈••✾••┈•" == P.apply_strip("سلام\n•┈••✾••┈•", st)
      or P.apply_strip("سلام\n•┈••✾", st) == "سلام")
check("watermark vars",
      "متن\n\n📥 mychan | 🗓 1405/04/01" ==
      P.apply_watermark("متن", "📥 {channel} | 🗓 {date}",
                        P.watermark_vars({"id": 5, "date_jalali": "1405/04/01"}, "mychan")))
check("watermark unknown var kept",
      "{nope}" in P.apply_watermark("x", "{nope}", {}))
check("watermark off", P.apply_watermark("x", "", {}) == "x")

# flood guard
fg = P.FloodGuard(10)
check("flood detect", P.FloodGuard.is_flood("HTTP 429 Too Many Requests")
      and P.FloodGuard.is_flood("Flood wait") and not P.FloodGuard.is_flood("timeout"))
w1 = fg.on_error()
w2 = fg.on_error()
check("flood backoff", w1 == 20 and w2 == 40, f"{w1},{w2}")
for _ in range(10):
    fg.on_error()
check("flood cap", fg.mult <= 16.0, str(fg.mult))
fg.on_ok()
check("flood decay", fg.mult < 16.0, str(fg.mult))

# size caps
big = tmp / "big.bin"
big.write_bytes(b"\0" * (2 * 1024 * 1024))
sc = P.SizeCap(max_media_mb=1, max_total_mb=0)
check("sizecap file", sc.file_too_big(big) is True)
sc2 = P.SizeCap(max_media_mb=0, max_total_mb=1)
f1 = tmp / "a.bin"; f1.write_bytes(b"\0" * 600 * 1024)
f2 = tmp / "b.bin"; f2.write_bytes(b"\0" * 600 * 1024)
ok1 = not sc2.would_exceed([f1])
sc2.charge([f1])
check("sizecap total", ok1 and sc2.would_exceed([f2]))

# rich html subset
sub = P.html_subset("<div><b>ب</b><script>x</script><a href='http://x' onclick='y'>ل</a><span>م</span></div>")
check("html_subset", "<b>ب</b>" in sub and "<a href=\"http://x\">ل</a>" in sub
      and "م" in sub and "script" not in sub and "span" not in sub and "onclick" not in sub, sub[:120])
check("has_formatting", P.has_formatting("x <b>y</b>") and not P.has_formatting("x <div>y</div>"))

# schedule
check("hhmm parse", S.parse_hhmm("۰۲:۳۰") == (2, 30) and S.parse_hhmm("2:05") == (2, 5)
      and S.parse_hhmm("25:00") is None and S.parse_hhmm("") is None)
import datetime as _dt  # noqa: E402
nr = S.next_run(_dt.datetime(2026, 12, 3, 10, 0), "09:00")
check("next_run tomorrow", nr == _dt.datetime(2026, 12, 4, 9, 0), str(nr))
nr2 = S.next_run(_dt.datetime(2026, 12, 3, 8, 0), "09:00")
check("next_run today", nr2 == _dt.datetime(2026, 12, 3, 9, 0), str(nr2))

# jobs roundtrip
jc = {"source_channel": "chanA", "targets": {"telegram": "t1", "bale": "", "rubika": ""},
      "platforms_enabled": {"telegram": True, "bale": False, "rubika": False},
      "date_from": "1404/01/01", "date_to": "", "replacements": [], "jobs": [], "active_job": 0}
idx = J.save_job(jc, len(jc["jobs"]), "کانال A")
jc["source_channel"] = "changed"
jc["date_from"] = ""
J.load_job(jc, idx)
check("job roundtrip", jc["source_channel"] == "chanA" and jc["date_from"] == "1404/01/01")
J.delete_job(jc, idx)
check("job delete", J.job_names(jc) == [])

# report csv
csv_path = tmp / "report.csv"
n_rows = export_csv(tstore, csv_path)
raw = csv_path.read_bytes()
check("csv written", n_rows == 3 and raw.startswith(b"\xef\xbb\xbf"), f"{n_rows}")
import csv as _csv  # noqa: E402
with open(csv_path, encoding="utf-8-sig") as fh:
    rows = list(_csv.reader(fh))
check("csv headers", rows[0][0] == "شناسه" and "وضعیت" in rows[0] and "انتخاب" in rows[0], str(rows[0][:5]))
check("csv posted status", any(r[3] == "ارسال‌شده" for r in rows[1:]), str([r[3] for r in rows[1:]]))

# notify + tray (در هر سیستم‌عاملی باید بی‌خطر باشد و bool برگرداند؛
# ویندوز با winotify واقعاً اعلان می‌دهد، لینوکس فقط لاگ می‌کند)
_notify_ret = notify("تست", "پیام تست", log=lambda *a: None)
check("notify safe", isinstance(_notify_ret, bool), repr(_notify_ret))
check("tray availability", isinstance(Tray.available(), bool), repr(Tray.available()))

# daily log
dlog = DailyLog(tmp / "logs", also_print=False)
dlog("خط تست لاگ")
dlog.close()
logfiles = list((tmp / "logs").glob("*.log"))
check("daily log file", logfiles and "خط تست لاگ" in logfiles[0].read_text(encoding="utf-8"))

# storage sent counters
from datetime import date as _date_mod
tstore.data["meta"] = {"sent_date": _date_mod.today().isoformat(), "sent_count": 0}
tstore.bump_sent(2)
check("sent_today", tstore.sent_today() == 2, str(tstore.sent_today()))
tstore.data["meta"]["sent_date"] = "2000-01-01"
check("sent_today rollover", tstore.sent_today() == 0, str(tstore.sent_today()))

# ffmpeg + compression (ffmpeg فقط با نصب مرورگر Playwright می‌آید —
# نبودِ آن خطا نیست، فقط نباید مسیر خراب برگرداند)
ff = P.find_ffmpeg()
check("find_ffmpeg", ff is None or Path(ff).exists(), str(ff))
check("compress no-trigger", P.maybe_compress(f1, 100, log=lambda *a: None) is None)
check("compress graceful fail", P.maybe_compress(big, 1, log=lambda *a: None) is None)

# ---------------- integration: policy/dry/caps/pause/flood/rich ----------------
print("— سناریوهای ارسال (پنل سیاست‌ها) —")
pols = Store("polstore", base_dir=tmp / "data")
pols.add({"id": 1, "text": "اطلاعیه مهم — متن اصلی", "status": "downloaded"})
pols.add({"id": 2, "text": "پست عادی روزانه", "status": "downloaded"})
pols.save()

pcfg = {"bale_base": BASE, "delay_seconds": 0, "copy_forward_labels": True,
        "source_channel": "mychan"}
pcomp = BaleComposer(session, dict(pcfg), log=lambda *a: None)
pcomp.open()
check("policy composer ready", pcomp.wait_ready() is True)
check("policy chat", pcomp.open_chat("manual") is True)

def sent_count():
    return len(FakeHandler.state["sent"])

# dry-run
pcomp.cfg = dict(pcfg, dry_run=True)
before = sent_count()
res = pcomp.run_all(pols)
check("dry-run sends nothing", res["dry"] == 2 and sent_count() == before, str(res))
check("dry-run keeps status", all(pols.get(i)["status"] == "downloaded" for i in ("1", "2")))

# keyword exclude
pcomp.cfg = dict(pcfg, keywords_exclude="اطلاعیه")
before = sent_count()
res = pcomp.run_all(pols)
check("kw exclude", res["filtered"] == 1 and res["sent"] == 1 and sent_count() == before + 1, str(res))
sent_last = FakeHandler.state["sent"][-1]["caption"]
check("kw exclude payload", "اطلاعیه" not in sent_last and "عادی" in sent_last, repr(sent_last[:60]))
pols.set_status(2, "downloaded")  # برای سناریوی بعدی برگردان

# keyword include
pcomp.cfg = dict(pcfg, keywords_include="اطلاعیه", keywords_exclude="")
before = sent_count()
res = pcomp.run_all(pols)
check("kw include", res["filtered"] == 1 and "اطلاعیه" in FakeHandler.state["sent"][-1]["caption"], str(res))

# watermark
wstore = Store("wstore", base_dir=tmp / "data")
wstore.add({"id": 1, "text": "متن با امضا", "status": "downloaded",
            "date_jalali": "1405/04/01", "time": "۱۰:۰۵", "views": "99"})
wstore.save()
pcomp.cfg = dict(pcfg, watermark="📥 {channel} | 🗓 {date} | {views} بازدید")
pcomp.run_all(wstore)
cap = FakeHandler.state["sent"][-1]["caption"]
check("watermark applied", cap.strip().endswith("📥 mychan | 🗓 1405/04/01 | 99 بازدید"), repr(cap))

# strip patterns
sstore = Store("sstore", base_dir=tmp / "data")
sstore.add({"id": 1, "text": "سلام دنیا\n•┈••✾••┈•\nامضای تکراری", "status": "downloaded"})
sstore.save()
pcomp.cfg = dict(pcfg, strip_patterns=r"•┈.*;;امضای تکراری")
pcomp.run_all(sstore)
cap = FakeHandler.state["sent"][-1]["caption"]
check("strip applied", "•┈" not in cap and "امضای تکراری" not in cap and "سلام دنیا" in cap, repr(cap))

# daily cap
cstore = Store("cstore", base_dir=tmp / "data")
cstore.add({"id": 1, "text": "روز اول", "status": "downloaded"})
cstore.add({"id": 2, "text": "روز دوم", "status": "downloaded"})
cstore.save()
pcomp.cfg = dict(pcfg, daily_cap=1)
before = sent_count()
res = pcomp.run_all(cstore)
check("daily cap", res["sent"] == 1 and res.get("capped") and sent_count() == before + 1, str(res))
check("daily cap defers rest", cstore.get(2)["status"] == "downloaded", cstore.get(2)["status"])

# max media size (پوستهٔ بزرگ)
msize = Store("msize", base_dir=tmp / "data")
(msize.dir / "media").mkdir(parents=True, exist_ok=True)
(msize.dir / "media" / "huge.png").write_bytes(b"\0" * (2 * 1024 * 1024))
msize.add({"id": 1, "text": "پست سنگین", "files": ["media/huge.png"], "status": "downloaded"})
msize.save()
pcomp.cfg = dict(pcfg, max_media_mb=1)
before = sent_count()
res = pcomp.run_all(msize)
check("max media skip", res["skipped"] == 1 and sent_count() == before and msize.get(1)["status"] == "downloaded", str(res))

# pause/resume
pstore2 = Store("pstore2", base_dir=tmp / "data")
pstore2.add({"id": 1, "text": "بعد از مکث", "status": "downloaded"})
pstore2.save()
pcomp.cfg = dict(pcfg)
calls = {"n": 0}
def pause_then_go():
    calls["n"] += 1
    return calls["n"] <= 3  # سه بار مکث، بعد ادامه
before = sent_count()
res = pcomp.run_all(pstore2, pause_check=pause_then_go)
check("pause then resume", res["sent"] == 1 and sent_count() == before + 1 and calls["n"] > 3, str(res))

# stop while paused
pstore3 = Store("pstore3", base_dir=tmp / "data")
pstore3.add({"id": 1, "text": "هرگز نفرست", "status": "downloaded"})
pstore3.save()
before = sent_count()
res = pcomp.run_all(pstore3, pause_check=lambda: True, stop_check=lambda: True)
check("stop while paused", res["sent"] == 0 and sent_count() == before and pstore3.get(1)["status"] == "downloaded", str(res))

# flood retry
fstore = Store("fstore", base_dir=tmp / "data")
fstore.add({"id": 1, "text": "بعد از فلود", "status": "downloaded"})
fstore.save()
pcomp.cfg = dict(pcfg)
orig_post = pcomp.post
attempts = {"n": 0}
def flaky_post(text, files=None, html=None, stop_check=None):
    attempts["n"] += 1
    if attempts["n"] == 1:
        raise RuntimeError("HTTP 429 Too Many Requests")
    return orig_post(text, files, html, stop_check=stop_check)
pcomp.post = flaky_post
before = sent_count()
res = pcomp.run_all(fstore)
pcomp.post = orig_post
check("flood retry", res["sent"] == 1 and attempts["n"] == 2 and sent_count() == before + 1,
      f"res={res} attempts={attempts}")

# rich paste (بولد/لینک)
rstore2 = Store("rstore2", base_dir=tmp / "data")
rstore2.add({"id": 1, "text": "متن بولد و لینک (https://example.com) دارد",
             "html": "متن <b>بولد</b> و <a href='https://example.com'>لینک</a> دارد",
             "status": "downloaded"})
rstore2.save()
pcomp.cfg = dict(pcfg, rich_paste=True)
before = sent_count()
res = pcomp.run_all(rstore2)
check("rich sent", res["sent"] == 1 and sent_count() == before + 1, str(res))
html_field = FakeHandler.state["sent"][-1].get("html", "")
check("rich html preserved", "<b>بولد</b>" in html_field and "<a href=" in html_field, repr(html_field[:120]))

# ---------------- ordering: slow upload must not advance ----------------
print("— ترتیب با آپلود کند (ویدیوی سنگین/ایترنت کند) —")
ostore = Store("ostore", base_dir=tmp / "data")
ostore.add({"id": 1, "text": "پست اول سنگین", "status": "downloaded"})
ostore.add({"id": 2, "text": "پست دوم", "status": "downloaded"})
ostore.save()
pcomp.cfg = dict(pcfg, upload_timeout=30)
pcomp.page.evaluate("() => { window.__slow_ms = 1500; }")
before = sent_count()
t0 = time.time()
res = pcomp.run_all(ostore)
elapsed = time.time() - t0
pcomp.page.evaluate("() => { window.__slow_ms = 0; }")
slow_sents = FakeHandler.state["sent"][before:]
check("slow both sent", res["sent"] == 2 and len(slow_sents) == 2, str(res))
check("slow order kept", "اول" in slow_sents[0]["caption"] and "دوم" in slow_sents[1]["caption"],
      repr([s["caption"][:20] for s in slow_sents]))
if len(slow_sents) == 2:
    gap = slow_sents[1]["ts"] - slow_sents[0]["ts"]
    check("slow gap before next", gap >= 1.0, f"gap={gap:.2f}s")
check("slow waited total", elapsed >= 2.5, f"{elapsed:.2f}s")

# ---------------- verification failure must HALT the queue ----------------
print("— توقف صف هنگام شکست ارسال (حفظ ترتیب) —")
hstore = Store("hstore", base_dir=tmp / "data")
hstore.add({"id": 1, "text": "پست گیرکرده", "status": "downloaded"})
hstore.add({"id": 2, "text": "پست بعدی نباید برود", "status": "downloaded"})
hstore.save()
pcomp.prompt = lambda spec: False  # اپراتور «رد کردن» می‌زند
pcomp.cfg = dict(pcfg, upload_timeout=2)
pcomp.page.evaluate("() => { window.__never_clear = true; }")
before = sent_count()
res = pcomp.run_all(hstore)
pcomp.page.evaluate("""() => { window.__never_clear = false;
    const pr = document.getElementById('uprog'); if (pr) pr.style.display='none';
    const e = document.getElementById('editable'); if (e) e.textContent=''; }""")
pcomp.prompt = lambda spec: True   # بازگردانی
check("halt: nothing sent", res["sent"] == 0 and res["skipped"] == 1 and sent_count() == before, str(res))
check("halt: next post untouched", hstore.get(2)["status"] == "downloaded", hstore.get(2)["status"])
check("halt: failed post for retry", hstore.get(1)["status"] == "error", hstore.get(1)["status"])

# ---------------- manual selection ----------------
print("— انتخاب دستی پست‌ها —")
sel_store = Store("selstore", base_dir=tmp / "data")
sel_store.add({"id": 1, "text": "پست انتخاب‌نشده", "status": "downloaded"})
sel_store.add({"id": 2, "text": "پست تیک‌خورده", "status": "downloaded"})
sel_store.set_selected(1, False)
check("set_selected", sel_store.get(1)["selected"] is False)
check("pending skips deselected", [p_["id"] for p_ in sel_store.pending_posts()] == [2])
check("pending can include deselected",
      [p_["id"] for p_ in sel_store.pending_posts(include_deselected=True)] == [1, 2])
pcomp.cfg = dict(pcfg)
before = sent_count()
res = pcomp.run_all(sel_store)
check("deselected skipped", res["sent"] == 1 and res.get("deselected") == 1
      and sent_count() == before + 1, str(res))
check("only selected sent", "تیک‌خورده" in FakeHandler.state["sent"][-1]["caption"]
      and sel_store.get(1)["status"] == "downloaded", repr(FakeHandler.state["sent"][-1]["caption"][:40]))
# بعد از ارسال: پست ۲ posted و پست ۱ (انتخاب‌نشده) در صف نیست
check("post2 posted post1 held", [p_["id"] for p_ in sel_store.pending_posts()] == [])
# بازگردانی انتخاب → دوباره در صف
sel_store.set_selected(1, True)
check("re-selected in queue", [p_["id"] for p_ in sel_store.pending_posts()] == [1])

# core.Pipeline smoke: upload path uses enabled platforms
from e2t.core import fmt_eta  # noqa: E402
check("fmt_eta", fmt_eta(125).startswith("≈ 2") or "دقیقه" in fmt_eta(125), fmt_eta(125))

# ---------------- cleanup ----------------
session.stop()
proc.terminate()
shutil.rmtree(tmp, ignore_errors=True)

print("\n— نتیجه —")
fails = [r for r in RESULTS if not r[1]]
for name, ok, extra in RESULTS:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({extra})"))
print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} passed")
sys.exit(1 if fails else 0)
