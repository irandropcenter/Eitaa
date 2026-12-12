# -*- coding: utf-8 -*-
"""منوی متنی برنامه (فارسی) — همان هستهٔ Pipeline را استفاده می‌کند."""
import sys
import threading

from . import jalali
from .config import load, save
from .core import Pipeline
from .platforms import PLATFORMS, enabled_list


def _utf8_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        import os as _os
        if _os.name == "nt":
            _os.system("")
    except Exception:
        pass


def _fmt_size(n: float) -> str:
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024:.0f} KB"


def _cli_prompt(spec: dict) -> bool:
    print(f"\n⚠️  [{spec.get('platform','')}] {spec.get('text','')}")
    for f in spec.get("files", []) or []:
        print(f"    📎 {f}")
    cap = spec.get("caption") or ""
    if cap:
        print("    📝 کپشن/متن (کپی کن):")
        print("    " + "─" * 40)
        print("    " + cap.replace("\n", "\n    "))
        print("    " + "─" * 40)
    ans = input("    Enter = انجام شد/ادامه   |   s = رد کردن: ").strip().lower()
    return ans != "s"


class CliApp:
    def __init__(self):
        self.cfg = load()
        self.stop_event = threading.Event()
        self.pipe = None

    def _pipe(self) -> Pipeline:
        if self.pipe is None:
            log = print
            if self.cfg.get("log_files", True):
                try:
                    from .logfile import DailyLog
                    fl = DailyLog()

                    def log(msg="", *a):
                        print(msg, *a)
                        fl(msg)
                except Exception:
                    log = print
            self.pipe = Pipeline(self.cfg, log=log, progress=lambda p: None,
                                 prompt=_cli_prompt, stop_event=self.stop_event)
        else:
            self.pipe.cfg = self.cfg
        return self.pipe

    def _stats_line(self):
        from .storage import Store
        from .eitaa_scraper import normalize_channel
        ch = normalize_channel(self.cfg.get("source_channel", ""))
        if not ch:
            return
        try:
            s = Store(ch).stats()
        except Exception:
            return
        print(f"   📊 پست‌ها: {s['total']} | آمادهٔ آپلود: {s['downloaded'] + s['new']} | "
              f"ارسال‌شده: {s['posted']} | رسانه: {_fmt_size(s['media_bytes'])}")

    # ---------- actions ----------
    def act_settings(self):
        c = self.cfg
        from .eitaa_scraper import normalize_channel
        print("\n── تنظیمات ──")
        src = input(f"کانال مبدا ایتا [{c.get('source_channel','')}]: ").strip()
        if src:
            c["source_channel"] = normalize_channel(src)
        print("مقصدها (Enter=بدون تغییر؛ برای انتخاب دستی کلمهٔ manual را بنویس):")
        for key in ("telegram", "bale", "rubika"):
            lbl = PLATFORMS[key]["label"]
            cur = (c.get("targets") or {}).get(key, "")
            v = input(f"  {lbl} [{cur or '-'}]: ").strip()
            if v:
                c.setdefault("targets", {})[key] = v.lstrip("@")
        en = c.setdefault("platforms_enabled", {})
        v = input("مقصدهای فعال (مثل: telegram,bale,rubika یا all) "
                  f"[{','.join(k for k in ('telegram','bale','rubika') if en.get(k)) or '-'}]: ").strip().lower()
        if v:
            keys = list(PLATFORMS) if v == "all" else [k.strip() for k in v.split(",") if k.strip() in PLATFORMS]
            for k in PLATFORMS:
                en[k] = k in keys
        d = input(f"مکث بین آپلودها به ثانیه [{c.get('delay_seconds',12)}]: ").strip()
        if d.isdigit():
            c["delay_seconds"] = max(1, int(d))
        print("بازهٔ تاریخ شمسی (مثل ۱۴۰۴/۰۷/۰۱ — خط تیره = پاک کردن — Enter = بدون تغییر):")
        df = input(f"  از [{c.get('date_from','') or '-'}]: ").strip()
        if df:
            c["date_from"] = "" if df == "-" else jalali.norm_digits(df)
        dt = input(f"  تا [{c.get('date_to','') or '-'}]: ").strip()
        if dt:
            c["date_to"] = "" if dt == "-" else jalali.norm_digits(dt)
        for lbl, v in (("از", c.get("date_from", "")), ("تا", c.get("date_to", ""))):
            if v and jalali.parse_jdate(v) is None:
                print(f"⚠ تاریخ {lbl} ({v}) معتبر نیست و نادیده گرفته می‌شود.")
        save(c)
        print("✓ ذخیره شد.")

    def act_advanced(self):
        c = self.cfg
        print("\n── تنظیمات پیشرفته ──")
        print(f"1) مرورگر = {c.get('browser')}   (auto/chrome/edge/brave/chromium)")
        print(f"2) نسخهٔ وب تلگرام = {c.get('web_version')}   (auto/k/a)")
        print(f"3) مکث صفحات ایتا = {c.get('eitaa_page_delay')}s")
        print(f"4) سقف صفحات = {c.get('max_pages')}  (۰=بی‌نهایت)")
        print(f"5) برچسب فوروارد = {c.get('copy_forward_labels')}")
        print("6) تبدیل لینک‌ها و آیدی‌ها (قوانین)")
        k = input("کدام مورد؟ (Enter=برگشت): ").strip()
        if k == "1":
            v = input("مرورگر: ").strip().lower()
            if v in ("auto", "chrome", "edge", "brave", "chromium"):
                c["browser"] = v
        elif k == "2":
            v = input("نسخه (k/a/auto): ").strip().lower()
            if v in ("k", "a", "auto"):
                c["web_version"] = v
        elif k == "3":
            try:
                c["eitaa_page_delay"] = max(0.2, float(input("ثانیه: ").strip()))
            except Exception:
                pass
        elif k == "4":
            v = input("تعداد: ").strip()
            if v.isdigit():
                c["max_pages"] = int(v)
        elif k == "5":
            c["copy_forward_labels"] = not c.get("copy_forward_labels", True)
        elif k == "6":
            self._edit_replacements(c)
        save(c)
        print("✓ ذخیره شد.")

    def _edit_replacements(self, c):
        rules = c.setdefault("replacements", [])
        while True:
            print("\nقوانین فعلی:")
            if not rules:
                print("  (هیچ)")
            for i, r in enumerate(rules, 1):
                to = r.get("to") or {}
                print(f" {i}) «{r.get('find')}» → تلگرام:{to.get('telegram') or '-'} | "
                      f"بله:{to.get('bale') or '-'} | روبیکا:{to.get('rubika') or '-'}")
            cmd = input("(a=افزودن | d شماره=حذف | Enter=برگشت): ").strip().lower()
            if not cmd:
                return
            if cmd == "a":
                find = input("عبارت در متن پست‌ها (لینک یا @آیدی): ").strip()
                if not find:
                    print("⚠ خالی است.")
                    continue
                to = {}
                for key in ("telegram", "bale", "rubika"):
                    to[key] = input(f"معادل در {PLATFORMS[key]['label']} (Enter=خالی): ").strip()
                rules.append({"find": find, "to": to})
                print("✓ افزوده شد.")
            elif cmd.startswith("d"):
                try:
                    idx = int(cmd.split()[1]) - 1
                    rules.pop(idx)
                    print("✓ حذف شد.")
                except Exception:
                    print("⚠ شماره نامعتبر.")

    def act_policy(self):
        c = self.cfg
        print("\n── سیاست متن و سقف‌های ارسال ──")
        print(f"1) 🧪 شبیه‌سازی (dry-run) = {c.get('dry_run', False)}")
        print(f"2) ✍️ حفظ بولد/لینک = {c.get('rich_paste', True)}")
        print(f"3) 📝 امضا/واترمارک = {c.get('watermark') or '(بدون)'}")
        print(f"4) 🔎 کلمات شامل = {c.get('keywords_include') or '(بدون)'}")
        print(f"5) ❌ کلمات مستثنی = {c.get('keywords_exclude') or '(بدون)'}  (حالت: {c.get('keyword_mode')})")
        print(f"6) 🧹 الگوهای حذف = {c.get('strip_patterns') or '(بدون)'}")
        print(f"7) 🛑 سقف روزانه = {c.get('daily_cap', 0)}  (۰=بی‌نهایت)")
        print(f"8) 📎 سقف هر فایل = {c.get('max_media_mb', 0)} MB | کل اجرا = {c.get('max_total_mb', 0)} MB")
        print(f"9) 🗜 فشرده‌سازی = {c.get('compress_media', False)} (از {c.get('compress_max_mb', 20)} MB)")
        k = input("کدام؟ (Enter=برگشت): ").strip()
        if k == "1":
            c["dry_run"] = not c.get("dry_run", False)
        elif k == "2":
            c["rich_paste"] = not c.get("rich_paste", True)
        elif k == "3":
            v = input("متن امضا (مثل: 📥 {channel} | 🗓 {date} — خالی=حذف): ").strip()
            c["watermark"] = v
        elif k == "4":
            v = input("کلمات شامل (با ویرگول — خالی=حذف): ").strip()
            c["keywords_include"] = v
        elif k == "5":
            v = input("کلمات مستثنی (با ویرگول — خالی=حذف): ").strip()
            c["keywords_exclude"] = v
            m = input("حالت (simple/regex) [simple]: ").strip().lower()
            c["keyword_mode"] = "regex" if m == "regex" else "simple"
        elif k == "6":
            v = input("regex ها با «;;» جدا — خالی=حذف: ").strip()
            c["strip_patterns"] = v
        elif k == "7":
            v = input("تعداد (۰=بی‌نهایت): ").strip()
            if v.isdigit():
                c["daily_cap"] = int(v)
        elif k == "8":
            v = input("سقف هر فایل MB (۰=بدون): ").strip()
            if v.replace(".", "").isdigit():
                c["max_media_mb"] = float(v)
            v = input("سقف کل اجرا MB (۰=بدون): ").strip()
            if v.replace(".", "").isdigit():
                c["max_total_mb"] = float(v)
        elif k == "9":
            c["compress_media"] = not c.get("compress_media", False)
        save(c)
        print("✓ ذخیره شد.")

    def act_watch(self):
        c = self.cfg
        from .schedule import parse_hhmm
        print("\n── نگهبان/زمان‌بندی ──")
        print(f"وضعیت: {'روشن' if c.get('watch_mode') else 'خاموش'} | "
              f"هر {c.get('watch_interval_minutes')} دقیقه | ساعت: {c.get('schedule_at') or '(بدون)'}")
        print("1) روشن/خاموش   2) فاصله (دقیقه)   3) ساعت اجرا (مثل ۰۲:۳۰)")
        k = input("کدام؟ (Enter=برگشت): ").strip()
        if k == "1":
            c["watch_mode"] = not c.get("watch_mode", False)
        elif k == "2":
            v = input("دقیقه: ").strip()
            if v.isdigit() and int(v) > 0:
                c["watch_interval_minutes"] = int(v)
        elif k == "3":
            v = input("ساعت (خالی=حذف): ").strip()
            if not v:
                c["schedule_at"] = ""
            elif parse_hhmm(v):
                c["schedule_at"] = v
            else:
                print("⚠ ساعت نامعتبر.")
        save(c)
        print("✓ ذخیره شد. برای شروع از منوی ۵ (اجرای کامل) یا نگهبان در پنل گرافیکی استفاده کن.")

    def act_csv(self):
        c = self.cfg
        from .eitaa_scraper import normalize_channel
        ch = normalize_channel(c.get("source_channel", ""))
        if not ch:
            print("✖ اول کانال مبدا را بنویس (منوی ۱).")
            return
        from .report import export_csv
        from .config import ROOT
        from .storage import Store
        import time as _t
        store = Store(ch, base_dir=ROOT / "data")
        path = ROOT / "data" / f"report_{ch}_{_t.strftime('%Y%m%d_%H%M')}.csv"
        n = export_csv(store, path)
        print(f"📤 خروجی ذخیره شد: {path} ({n} پست)")

    def act_select(self):
        from .storage import Store
        from .eitaa_scraper import normalize_channel
        from .report import infer_type
        from .config import ROOT
        ch = normalize_channel(self.cfg.get("source_channel", ""))
        if not ch:
            print("✖ اول کانال مبدا را بنویس (منوی ۱).")
            return
        store = Store(ch, base_dir=ROOT / "data")
        ids = store.ids_sorted()
        if not ids:
            print("هنوز پستی دانلود نشده.")
            return
        while True:
            print("\n(دوبار کلیک = تیک در نسخهٔ گرافیکی؛ اینجا شماره‌ها را toggle کنید)")
            for i in ids:
                m = store.get(i) or {}
                tick = "☑" if m.get("selected", True) else "☐"
                print(f"  {tick} {i:>4}  {m.get('date_jalali') or '—':<10} "
                      f"{infer_type(m):<10} {(m.get('text') or '')[:44]}")
            v = input("شماره‌های toggle (مثلاً 1,3,5-8) یا Enter=پایان: ").strip()
            if not v:
                break
            try:
                for part in v.replace("،", ",").split(","):
                    part = part.strip()
                    if "-" in part:
                        a, b = part.split("-", 1)
                        rng = range(int(a), int(b) + 1)
                    else:
                        rng = [int(part)]
                    for n in rng:
                        if str(n) in store.data["messages"]:
                            m = store.data["messages"][str(n)]
                            m["selected"] = not m.get("selected", True)
                store.save()
            except Exception as e:
                print(f"⚠ {e}")

    def act_reset(self):
        from .eitaa_scraper import normalize_channel
        from .storage import Store, reset_channel_memory
        ch = normalize_channel(self.cfg.get("source_channel") or "")
        if not ch:
            print("✖ اول کانال مبدا را بنویس (منوی ۱).")
            return
        try:
            n = Store(ch).stats()["total"]
        except Exception:
            n = 0
        if not n:
            print(f"برای «{ch}» چیزی ذخیره نشده؛ چیزی برای پاک کردن نیست.")
            return
        print(f"\n⚠ حافظهٔ ذخیرهٔ «{ch}» ({n} پست + رسانه‌ها + وضعیت ارسال‌ها) پاک شود؟")
        print("  (خودِ کانال مبدا و تنظیمات پاک نمی‌شود)")
        ans = input("  تایید: بله / n: ").strip().lower()
        if ans not in ("بله", "b", "y", "yes"):
            print("انصراف.")
            return
        if reset_channel_memory(ch):
            print(f"✓ حافظهٔ «{ch}» پاک شد — با منوی ۳ دوباره دانلود کن.")
        else:
            print("✖ پاک کردن ممکن نشد.")

    def act_jobs(self):
        from . import jobs as jobs_mod
        c = self.cfg
        print("\n── مشاغل (پروفایل‌های چندکانال) ──")
        names = jobs_mod.job_names(c)
        if not names:
            print("  (هیچ شغلی ذخیره نشده)")
        for i, nm in enumerate(names, 1):
            print(f"  {i}) {nm}")
        print("s) ذخیرهٔ تنظیمات فعلی به‌عنوان شغل | l) بارگذاری | d) حذف | Enter=برگشت")
        k = input("کدام؟ ").strip().lower()
        if k == "s":
            nm = input("نام شغل: ").strip()
            jobs_mod.save_job(c, len(c.get("jobs") or []), nm)
        elif k == "l":
            v = input("شمارهٔ شغل: ").strip()
            if v.isdigit():
                try:
                    jobs_mod.load_job(c, int(v) - 1)
                    print(f"✓ بارگذاری شد: {jobs_mod.job_names(c)[int(v)-1]}")
                except Exception as e:
                    print(f"✖ {e}")
        elif k == "d":
            v = input("شمارهٔ شغل: ").strip()
            if v.isdigit():
                jobs_mod.delete_job(c, int(v) - 1)
        save(c)

    def act_connect(self):
        self._pipe().connect()
        print("✓ مرورگر آماده است.")

    def act_download(self):
        self.stop_event.clear()
        try:
            self._pipe().download()
        except RuntimeError as e:
            print(f"✖ {e}")
        except Exception as e:
            print(f"✖ {e}")

    def _choose_platforms(self) -> list:
        en = enabled_list(self.cfg)
        if not en:
            print("✖ هیچ مقصدی فعال نیست (منوی ۱).")
            return []
        print("   مقصدهای فعال: " + ", ".join(PLATFORMS[k]["label"] for k in en))
        v = input("   همه اجرا شوند؟ (Enter=همه / نام‌ها با کاما): ").strip().lower()
        if not v or v == "all":
            return en
        keys = [k.strip() for k in v.split(",") if k.strip() in PLATFORMS]
        return [k for k in keys if k in en] or en

    def act_upload(self):
        self.stop_event.clear()
        keys = self._choose_platforms()
        if not keys:
            return
        try:
            self._pipe().upload(keys)
        except RuntimeError as e:
            print(f"✖ {e}")
        except Exception as e:
            print(f"✖ {e}")

    def act_full(self):
        self.stop_event.clear()
        try:
            p = self._pipe()
            p.download()
            keys = enabled_list(self.cfg)
            if keys and not self.stop_event.is_set():
                p.upload(keys)
        except Exception as e:
            print(f"✖ {e}")

    def act_test(self):
        self.stop_event.clear()
        keys = self._choose_platforms()
        if not keys:
            return
        try:
            self._pipe().test(keys)
        except Exception as e:
            print(f"✖ {e}")

    # ---------- menu ----------
    def run(self):
        _utf8_console()
        while True:
            print()
            print("=" * 60)
            print("  E2T  —  کپی کانال ایتا ← تلگرام / بله / روبیکا (بدون API)")
            print("=" * 60)
            self._stats_line()
            print(" 1) تنظیم کانال مبدا، مقصدها و مقصدهای فعال")
            print(" 2) اتصال به مرورگر (کروم/اج خودت)")
            print(" 3) دانلود کامل کانال ایتا روی هارد (resume دارد)")
            print(" 4) آپلود به پیام‌رسان‌های انتخابی")
            print(" 5) اجرای کامل: دانلود + آپلود")
            print(" 6) ارسال پیام تست")
            print(" 7) تنظیمات پیشرفته")
            print(" 8) سیاست متن: امضا، کلمات کلیدی، سقف‌ها، dry-run")
            print(" 9) نگهبان/زمان‌بندی (بررسی خودکار هر X دقیقه یا ساعت ثابت)")
            print("10) خروجی CSV وضعیت پست‌ها (برای Excel)")
            print("11) مشاغل (چند کانال/بازه با یک کلیک)")
            print("12) انتخاب دستی پست‌ها (ارسال فقط تیک‌خورده‌ها)")
            print("13) 🧹 ریست حافظهٔ ذخیرهٔ کانال (حذف پست‌ها/رسانه‌ها)")
            print(" 0) خروج")
            k = input("انتخاب: ").strip()
            try:
                if k == "1":
                    self.act_settings()
                elif k == "2":
                    self.act_connect()
                elif k == "3":
                    self.act_download()
                elif k == "4":
                    self.act_upload()
                elif k == "5":
                    self.act_full()
                elif k == "6":
                    self.act_test()
                elif k == "7":
                    self.act_advanced()
                elif k == "8":
                    self.act_policy()
                elif k == "9":
                    self.act_watch()
                elif k == "10":
                    self.act_csv()
                elif k == "11":
                    self.act_jobs()
                elif k == "12":
                    self.act_select()
                elif k == "13":
                    self.act_reset()
                elif k == "0":
                    if self.pipe:
                        self.pipe.session.stop()
                    print("خداحافظ!")
                    return
            except KeyboardInterrupt:
                print("\n⏸ برگشت به منو (وضعیت ذخیره می‌ماند).")
            except Exception as e:
                print(f"✖ خطا: {e}")
                if self.cfg.get("debug"):
                    import traceback
                    traceback.print_exc()


def main():
    CliApp().run()


if __name__ == "__main__":
    main()
