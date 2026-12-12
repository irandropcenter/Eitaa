# -*- coding: utf-8 -*-
"""تست‌های واحدِ بدون مرورگر — در هر سیستم‌عاملی و بدون کرومیوم اجرا می‌شود.

پوشش: config, storage, jalali, policy, schedule, jobs, report, logfile,
notify, tray, composer (منطق خالص + تأیید ارسال با صفحهٔ قلابی)، core و
اسکرپر (توابع خالص). اجرای end-to-end با مرورگر: tests/run_tests.py

خروجی: خط به خط ✓/✖ و کد خروج ۱ در صورت شکست.
"""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond), extra))
    print(("  ✓ " if cond else "  ✖ ") + name + (f"  [{extra}]" if extra and not cond else ""))


import jdatetime  # noqa: E402

from e2t import config as C  # noqa: E402
from e2t import jalali  # noqa: E402
from e2t import jobs as J  # noqa: E402
from e2t import policy as P  # noqa: E402
from e2t import schedule as S  # noqa: E402
from e2t import storage as ST  # noqa: E402
from e2t.browser import port_open  # noqa: E402
from e2t.composer import (WebComposer, apply_replacements, build_rules,  # noqa: E402
                          split_text)
from e2t.core import Pipeline, fmt_eta  # noqa: E402
from e2t.eitaa_scraper import (EitaaScraper, html_to_text, is_noise_text,  # noqa: E402
                               normalize_channel, resolve_post_years)
from e2t.logfile import DailyLog  # noqa: E402
from e2t.notify import notify  # noqa: E402
from e2t.report import export_csv, infer_type  # noqa: E402
from e2t.tray import Tray  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="e2t_unit_"))

# ================= config =================
print("— config —")
cfg_path = C.CONFIG_PATH
_cfg_backup = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else None
try:
    cfg = C.load()
    check("config defaults", cfg["delay_seconds"] == 12 and cfg["targets"]["telegram"] == "")
    cfg["eitaa_base"] = "http://mirror.local"
    cfg["telegram_base"] = "http://tg.local"
    cfg["source_channel"] = "mychan"
    C.save(cfg)
    cfg2 = C.load()
    check("base overrides survive save", cfg2.get("eitaa_base") == "http://mirror.local"
          and cfg2.get("telegram_base") == "http://tg.local", str(cfg2.get("eitaa_base")))
    check("source channel roundtrip", cfg2.get("source_channel") == "mychan")
    # مهاجرت config قدیمی (target تکی)
    cfg_path.write_text(json.dumps({"target": "@old", "source_channel": "c1"}),
                        encoding="utf-8")
    cfg3 = C.load()
    check("legacy target migration", cfg3["targets"]["telegram"] == "@old"
          and cfg3["platforms_enabled"]["telegram"] is True)
    # مقدار خراب نباید load را بشکند
    cfg_path.write_text(json.dumps({"delay_seconds": "oops"}), encoding="utf-8")
    cfg4 = C.load()
    check("junk value tolerated", cfg4.get("delay_seconds") == "oops")
    # فایل JSON خراب
    cfg_path.write_text("{not json", encoding="utf-8")
    cfg5 = C.load()
    check("corrupt config tolerated", cfg5.get("delay_seconds") == 12)
finally:
    if _cfg_backup is None:
        cfg_path.unlink(missing_ok=True)
    else:
        cfg_path.write_text(_cfg_backup, encoding="utf-8")

# ================= storage =================
print("— storage —")
store = ST.Store("unitchan", base_dir=tmp / "data")
store.add({"id": 2, "text": "دوم", "status": "new"})
store.add({"id": 1, "text": "اول", "status": "new"})
store.save()
check("ids sorted numerically", store.ids_sorted() == ["1", "2"], str(store.ids_sorted()))
check("has/get", store.has(1) and store.get(1)["text"] == "اول")
store.set_status(1, "posted")
check("status", store.get(1)["status"] == "posted")
pend = store.pending_posts()
check("pending excludes posted", [p["id"] for p in pend] == [2], str([p["id"] for p in pend]))
store.set_selected(2, False)
check("deselected skipped", [p["id"] for p in store.pending_posts()] == [])
check("include_deselected",
      [p["id"] for p in store.pending_posts(include_deselected=True)] == [2])
store.set_selected(2, True)
check("re-selected in queue", [p["id"] for p in store.pending_posts()] == [2])
st = store.stats()
check("stats", st["total"] == 2 and st["posted"] == 1 and st["new"] == 1, str(st))
# بازه تاریخ
store.add({"id": 3, "text": "سوم", "status": "new", "date_iso": "2026-01-01"})
store.add({"id": 4, "text": "چهارم", "status": "new", "date_iso": "2026-06-01"})
r = store.pending_posts(date_from="2026-03-01", date_to="2026-12-31")
# id3 (2026-01-01) قبل از بازه → حذف؛ id4 داخل بازه؛ id2 بدون تاریخ → طراحی:
# «پستِ بدون تاریخ داخل بازه فرض می‌شود» (با هشدار در گزارش)
check("date range filter", [p["id"] for p in r] == [2, 4], str([p["id"] for p in r]))
# بدون تاریخ داخل بازه فرض می‌شود
r2 = store.pending_posts(date_from="2026-03-01")
check("no-date assumed in range", 2 in [p["id"] for p in r2], str([p["id"] for p in r2]))
# شناسهٔ خراب در manifest نباید کرش کند
store.data["messages"]["junk-key"] = {"id": "junk"}
try:
    ids = store.ids_sorted()
    ok = all(str(i).isdigit() for i in ids)
except Exception as e:
    ok = False
    ids = str(e)
check("corrupt manifest key filtered", ok, str(ids))
# سقف روزانه
store.data["meta"] = {"sent_date": time.strftime("%Y-%m-%d"), "sent_count": 2}
check("sent_today", store.sent_today() == 2)
store.bump_sent(1)
check("bump_sent", store.sent_today() == 3)
store.data["meta"]["sent_date"] = "2000-01-01"
check("sent rollover", store.sent_today() == 0)
# رسانه
(store.dir / "media").mkdir(parents=True, exist_ok=True)
rel = store.save_media_bytes(5, 0, b"fake", ".png")
check("media roundtrip", store.media_exists(5, 0) and rel == "media/5_0.png",
      str(store.media_abs_path(5, 0)))

# ================= jalali =================
print("— jalali —")
check("parse_jdate", jalali.parse_jdate("۱۴۰۴/۰۷/۰۱") == (1404, 7, 1)
      and jalali.parse_jdate("1404-7-1") == (1404, 7, 1)
      and jalali.parse_jdate("1404/13/40") is None
      and jalali.parse_jdate("بدون تاریخ") is None)
check("j2iso", jalali.j2iso(1404, 7, 1) == "2025-09-23", jalali.j2iso(1404, 7, 1))
check("parse_post_date", jalali.parse_post_date("۱۰:۵۱ ۱ تیر") == (4, 1)
      and jalali.parse_post_date("۷:۵۱") is None)
f, t, fl, tl = jalali.range_to_iso("", "")
check("empty range labels", f is None and t is None and fl == "" and tl == "")
f2, t2, fl2, tl2 = jalali.range_to_iso("۱۴۰۴/۰۱/۰۱", "۱۴۰۴/۰۳/۳۱")
check("range to iso", f2 < t2 and fl2 == "1404/01/01", f"{f2}..{t2}")
check("in_range no-date inside", jalali.in_range(None, f2, t2) is True)
check("in_range outside", jalali.in_range("2020-01-01", f2, t2) is False)

# resolve_post_years قطعی (بدون وابستگی به امروز)
posts = [{"jm": 5, "jd": 3}, {"jm": 4, "jd": 10}, {"jm": None}, {"jm": 4, "jd": 1}]
resolve_post_years(posts, jdatetime.date(1405, 9, 12))
check("resolve_post_years", posts[0]["jy"] == 1405 and posts[1]["jy"] == 1405
      and posts[2]["jy"] is None and posts[3]["jy"] == 1405, str(posts))
posts2 = [{"jm": 1, "jd": 1}, {"jm": 12, "jd": 28}]
resolve_post_years(posts2, jdatetime.date(1405, 9, 12))
check("resolve across new year", posts2[0]["jy"] == 1405 and posts2[1]["jy"] == 1404,
      str(posts2))

# ================= policy =================
print("— policy —")
check("kw include", P.filter_text("اطلاعیه مهم", ["اطلاعیه"], [], "simple")[0] is True)
check("kw exclude wins", P.filter_text("اطلاعیه فوری", ["اطلاعیه"], ["فوری"], "simple")[0] is False)
check("kw regex", P.filter_text("شماره ۱۲۳", [r"شماره\s+\d+"], [], "regex")[0] is True)
check("kw parse", P.parse_keywords("a, b;;c\nd") == ["a", "b", "c", "d"])
# جداکنندهٔ الگوها فقط ;; و خط جدید (ویرگول داخل regex نباید بشکند)
pats = P.parse_patterns(r"\d{2,3};;امضا")
check("patterns ;; split", len(pats) == 2, str(len(pats)))
pats2 = P.parse_patterns(r"a{1,2},b")
check("pattern keeps comma", len(pats2) == 1 and pats2[0].pattern == r"a{1,2},b",
      str([p.pattern for p in pats2]))
check("strip", P.apply_strip("سلام\n•┈••✾", P.parse_patterns(r"•┈.*")) == "سلام")
check("watermark", P.apply_watermark("متن", "📥 {channel}",
                                     P.watermark_vars({"id": 5}, "ch")) == "متن\n\n📥 ch")
check("watermark unknown kept", "{nope}" in P.apply_watermark("x", "{nope}", {}))
fg = P.FloodGuard(10)
check("flood", P.FloodGuard.is_flood("HTTP 429 Too Many") and fg.on_error() == 20)
sc = P.SizeCap(max_media_mb=1, max_total_mb=0)
big = tmp / "big.bin"
big.write_bytes(b"\0" * (2 * 1024 * 1024))
check("sizecap", sc.file_too_big(big) is True)
sub = P.html_subset("<div><b>ب</b><script>x</script><a href='http://x' onclick='y'>ل</a></div>")
check("html_subset", "<b>ب</b>" in sub and "script" not in sub and "onclick" not in sub, sub[:80])
check("has_formatting", P.has_formatting("x <b>y</b>") and not P.has_formatting("x <div>y</div>"))
ff = P.find_ffmpeg()
check("find_ffmpeg safe", ff is None or Path(ff).exists(), str(ff))
check("compress no-trigger", P.maybe_compress(big, 0, log=lambda *a: None) is None)

# ================= schedule / jobs / report =================
print("— schedule / jobs / report —")
check("hhmm", S.parse_hhmm("۰۲:۳۰") == (2, 30) and S.parse_hhmm("25:00") is None)
import datetime as dt  # noqa: E402
check("next_run", S.next_run(dt.datetime(2026, 12, 3, 10, 0), "09:00")
      == dt.datetime(2026, 12, 4, 9, 0))
jc = {"source_channel": "A", "targets": {"telegram": "t", "bale": "", "rubika": ""},
      "platforms_enabled": {"telegram": True, "bale": False, "rubika": False},
      "date_from": "1404/01/01", "date_to": "", "replacements": [], "jobs": []}
idx = J.save_job(jc, len(jc["jobs"]), "شغل A")
jc["source_channel"] = "changed"
J.load_job(jc, idx)
check("job roundtrip", jc["source_channel"] == "A" and jc["date_from"] == "1404/01/01")
J.delete_job(jc, idx)
check("job delete", J.job_names(jc) == [])
csv_path = tmp / "r.csv"
n = export_csv(store, csv_path)
raw = csv_path.read_bytes()
check("csv", n >= 2 and raw.startswith(b"\xef\xbb\xbf"), str(n))
check("infer_type", infer_type({}) == "متن" and infer_type(
    {"media": [{"kind": "video"}]}) == "ویدیو")

# ================= notify / tray / logfile =================
print("— notify / tray / logfile —")
check("notify safe", isinstance(notify("t", "m", log=lambda *a: None), bool))
check("tray safe", isinstance(Tray.available(), bool))
dlog = DailyLog(tmp / "logs", also_print=False)
dlog("خط تست")
dlog.close()
check("daily log", any("خط تست" in f.read_text(encoding="utf-8")
                       for f in (tmp / "logs").glob("*.log")))

# ================= scraper pure functions =================
print("— scraper (توابع خالص) —")
check("normalize_channel", normalize_channel("https://eitaa.com/s/mychan/5") == "mychan"
      and normalize_channel("@c2") == "c2" and normalize_channel("c3") == "c3"
      and normalize_channel("") == "")
from bs4 import BeautifulSoup  # noqa: E402
t = html_to_text(BeautifulSoup("<div>خط۱<br>خط۲ <a href='https://x.y'>لینک</a></div>",
                               "html.parser").select_one("div"))
check("html_to_text", t == "خط۱\nخط۲ لینک (https://x.y)", repr(t))
t2 = html_to_text(BeautifulSoup("<div><a href='/s/ch/1'>متن</a></div>",
                                "html.parser").select_one("div"),
                  base="https://eitaa.com")
check("html_to_text relative link + base", t2 == "متن (https://eitaa.com/s/ch/1)", repr(t2))

# نویز/CTA (مثل دکمهٔ «مشاهده») نباید متن پست شود
check("noise: مشاهده", is_noise_text("مشاهده"))
check("noise: مشاهده punct", is_noise_text("  مشاهده.  "))
check("noise: views footer fa", is_noise_text("۱۲۳ مشاهده"))
check("noise: views footer en", is_noise_text("1234 مشاهده"))
check("noise: read more", is_noise_text("Read more"))
check("noise: مشاهده+url", is_noise_text("مشاهده (https://x.y/z)"))
check("not noise: real text", not is_noise_text("این یک متن واقعی از پست است"))
check("not noise: empty", not is_noise_text(""))
check("not noise: bare url", not is_noise_text("(https://x.y/z)"))

# parse_posts: متن نویزی/CTA → لینک واقعی یا خالی (ذخیره نشود)
scr = EitaaScraper(None, "ch", "https://eitaa.com",
                   ST.Store("unitchan", base_dir=tmp / "data"),
                   log=lambda *a: None)


def _noise_block(cta, extra=""):
    return ("<div class='tgme_widget_message'>"
            "<a class='tgme_widget_message_date' href='/s/ch/78'>۱۲ مهر</a>"
            f"<div class='tgme_widget_message_text'>{cta}</div>"
            f"{extra}</div>")


posts = scr.parse_posts(_noise_block("<a href='/s/ch/76'>مشاهده</a>"))
check("noise CTA → other-post link kept",
      posts and posts[0]["text"] == "https://eitaa.com/s/ch/76",
      repr(posts[0]["text"] if posts else None))
posts = scr.parse_posts(_noise_block("<a href='/s/ch/78'>مشاهده</a>"))
check("noise CTA → self link emptied",
      posts and posts[0]["text"] == "",
      repr(posts[0]["text"] if posts else None))
posts = scr.parse_posts(
    _noise_block("مشاهده", "<div class='post_body'>متن واقعی پست اینجاست</div>"))
check("noise + real sibling text",
      posts and posts[0]["text"] == "متن واقعی پست اینجاست",
      repr(posts[0]["text"] if posts else None))

# ریست حافظهٔ ذخیرهٔ کانال
_rd = tmp / "data" / "eitaa_resetchan"
_rd.mkdir(parents=True, exist_ok=True)
(_rd / "manifest.json").write_text("{}", encoding="utf-8")
check("reset memory removes dir",
      ST.reset_channel_memory("resetchan", tmp / "data") is True and not _rd.exists())
check("reset memory missing dir",
      ST.reset_channel_memory("resetchan", tmp / "data") is False)
check("reset memory empty channel",
      ST.reset_channel_memory("", tmp / "data") is False)

# ================= composer pure functions =================
print("— composer (منطق خالص) —")
s = split_text("a\n\n" + "b\n\n" * 3000, 4000)
check("split_text", all(len(x) <= 4000 for x in s) and len(s) >= 2, str(len(s)))
rules = build_rules({"replacements": [
    {"find": "old", "to": {"telegram": "", "bale": "B", "rubika": ""}},
    {"find": "eitaa.com/x", "to": {"bale": r"C:\new", "telegram": "", "rubika": ""}},
]}, "bale")
check("build_rules platform+order", len(rules) == 2 and rules[0][0] == "eitaa.com/x",
      str(rules))
out = apply_replacements("go old and eitaa.com/x", rules)
check("replacements apply", "B" in out and "old" not in out, out)
check("replacement backslash literal", r"C:\new" in out and "\n" not in out, repr(out))

# ================= core =================
print("— core —")
check("fmt_eta", fmt_eta(125).startswith("≈ 2") and fmt_eta(None) == "—"
      and fmt_eta(0) == "—")
msgs = []
pipe = Pipeline({"source_channel": "x"}, log=msgs.append)
pipe._log_range("", "")
pipe._log_range("1404/01/01", "")
check("range log only when set", len(msgs) == 1 and "1404/01/01" in msgs[0], str(msgs))
check("enabled import", callable(pipe.upload) and callable(pipe.download))

# ================= composer send-confirmation (صفحهٔ قلابی) =================
print("— تأیید ارسال (_wait_sent با صفحهٔ قلابی) —")


class FakePage:
    """evaluate قلابی: هر بار یک state از صف می‌خواند (آخرین state تکرار می‌شود)."""

    def __init__(self, states, repeat_last=True):
        self.states = list(states)
        self.i = 0
        self.repeat_last = repeat_last

    def evaluate(self, _js, *_a):
        if self.i < len(self.states) - 1:
            st = self.states[self.i]
            self.i += 1
            return st
        if self.repeat_last:
            return self.states[-1]
        st = self.states[self.i]
        self.i += 1
        return st


def make_comp(states, timeout=1.0):
    c = WebComposer(session=None, cfg={"upload_timeout": timeout},
                    log=lambda *a: None, prompt=lambda spec: False)
    c.page = FakePage(states)
    return c


def state(text="", files=0, uploading=False, count=0, pending=False, sent=False):
    return {"text": text, "files": files, "uploading": uploading, "msgCount": count,
            "msgStatus": {"found": True, "pending": pending, "sent": sent, "eye": False}}


# سناریو ۱ (رگرسیون باگ قدیمی): پیام قبلیِ چت تیک‌خورده ولی ارسالِ جدید هنوز
# قطعی نشده — نباید فوراً «ارسال‌شده» اعلام شود
c = make_comp([state(text="متن در ویرایشگر", count=5, sent=True)], timeout=0.7)
t0 = time.time()
ok = c._wait_sent(msg_before=5)
check("stale tick NOT trusted", ok is False and time.time() - t0 >= 0.6,
      f"ok={ok} dt={time.time()-t0:.2f}")

# سناریو ۲: حالت عادی — پیام جدید با ساعت، بعد تیک
c = make_comp([
    state(text="x", count=7, pending=True),
    state(count=7, sent=True),
    state(count=7, sent=True),
], timeout=2.0)
check("normal send confirmed", c._wait_sent(msg_before=5) is True)

# سناریو ۳: ارسال گیرکرده (پیام معلق می‌ماند) → timeout
c = make_comp([state(text="x", count=7, uploading=True, pending=True)], timeout=0.7)
t0 = time.time()
ok = c._wait_sent(msg_before=5)
check("stuck send times out", ok is False and time.time() - t0 >= 0.6, f"ok={ok}")

# سناریو ۴: پلتفرم بدون شمارندهٔ پیام — ویرایشگر خالیِ پایدار
c = make_comp([state(), state(), state(), state()], timeout=2.0)
check("stable cleared confirms", c._wait_sent(msg_before=None) is True)

# سناریو ۵: خواندن وضعیت شکست می‌خورد → تأیید جعلی نمی‌شود
class BrokenPage:
    def evaluate(self, *_a, **_k):
        raise RuntimeError("page gone")


c = WebComposer(session=None, cfg={"upload_timeout": 0.7}, log=lambda *a: None)
c.page = BrokenPage()
t0 = time.time()
ok = c._wait_sent(msg_before=3)
check("unreadable state not confirmed", ok is False and time.time() - t0 >= 0.6,
      f"ok={ok}")

# سناریو ۶: خواندن اول شکست، بعد موفق — بدون شمارنده، ویرایشگر خالی → تأیید
c = make_comp([state(), state(), state()], timeout=2.0)
orig_eval = c.page.evaluate
calls = {"n": 0}


def flaky_eval(*a, **k):
    calls["n"] += 1
    if calls["n"] == 1:
        raise RuntimeError("transient")
    return orig_eval(*a, **k)


c.page.evaluate = flaky_eval
check("transient read failure recovers", c._wait_sent(msg_before=None) is True)

# ================= browser =================
print("— browser —")
check("port closed", port_open(1) is False)

# ================= cleanup =================
shutil.rmtree(tmp, ignore_errors=True)

print("\n— نتیجه —")
fails = [r for r in RESULTS if not r[1]]
for name, ok, extra in RESULTS:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({extra})"))
print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} passed")
sys.exit(1 if fails else 0)
