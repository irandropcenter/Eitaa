# -*- coding: utf-8 -*-
"""هستهٔ برنامه: هماهنگی مرورگر + اسکرپ ایتا + آپلود به هر پیام‌رسان.

همهٔ عملیات با callback های log/progress/prompt و stop_event کار می‌کنند،
بنابراین هم CLI و هم GUI بدون تکرار منطق، از همین کلاس استفاده می‌کنند.
"""
import time

from . import jalali
from .browser import BrowserSession
from .storage import Store
from .eitaa_scraper import EitaaScraper, ScrapeError, normalize_channel
from .composer import make_composer
from .platforms import PLATFORMS


def fmt_eta(sec: float) -> str:
    if sec is None or sec <= 0 or sec != sec:
        return "—"
    sec = int(sec)
    if sec < 90:
        return f"≈ {sec} ثانیه"
    m = sec // 60
    if m < 90:
        return f"≈ {m} دقیقه و {sec % 60} ثانیه"
    h = m // 60
    return f"≈ {h} ساعت و {m % 60} دقیقه"


class Pipeline:
    def __init__(self, cfg, log=print, progress=None, prompt=None, stop_event=None):
        self.cfg = cfg
        self.log = log
        self.progress = progress or (lambda p: None)
        self.prompt = prompt or (lambda spec: True)
        self.stop_event = stop_event
        # توقف/ادامه: روشن = در حال اجرا، خاموش = مکث
        self.pause_event = __import__("threading").Event()
        self.pause_event.set()
        self.session = BrowserSession()
        self.store = None
        self._dl_state = {"t0": None}
        self._up_state = {"n": 0, "sum": 0.0}

    def pause(self):
        self.pause_event.clear()
        self.log("⏸ مکث — روی «ادامه» بزنید.")

    def resume(self):
        self.pause_event.set()
        self.log("▶ ادامهٔ ارسال.")

    @property
    def paused(self) -> bool:
        return not self.pause_event.is_set()

    def _pause_check(self) -> bool:
        return not self.pause_event.is_set()

    # ---------- helpers ----------
    def stopped(self) -> bool:
        return bool(self.stop_event and self.stop_event.is_set())

    def _channel(self) -> str:
        ch = normalize_channel(self.cfg.get("source_channel", ""))
        if not ch:
            raise RuntimeError("اول کانال مبدا ایتا را تنظیم کنید.")
        return ch

    def connect(self) -> str:
        """اتصال/اجرای مرورگر واقعی ویندوز."""
        name = self.session.start(prefer=self.cfg.get("browser", "auto"), log=self.log)
        return name

    def _need_store(self) -> Store:
        ch = self._channel()
        self.store = Store(ch)
        return self.store

    # ---------- date range ----------
    def _date_range(self):
        f_iso, t_iso, f_lbl, t_lbl = jalali.range_to_iso(
            self.cfg.get("date_from", ""), self.cfg.get("date_to", ""))
        return f_iso, t_iso, f_lbl, t_lbl

    def _log_range(self, f_lbl, t_lbl):
        if f_lbl != "ابتدا" or t_lbl != "انتها":
            self.log(f"🗓 بازهٔ تاریخ شمسی: از {f_lbl} تا {t_lbl}")

    # ---------- download ----------
    def download(self) -> dict:
        self.connect()
        ch = self._channel()
        store = self._need_store()
        f_iso, t_iso, f_lbl, t_lbl = self._date_range()
        self._log_range(f_lbl, t_lbl)
        scraper = EitaaScraper(
            self.session, ch,
            self.cfg.get("eitaa_base", "https://eitaa.com"),
            store, log=self.log,
            page_delay=float(self.cfg.get("eitaa_page_delay", 0.6)),
            debug=bool(self.cfg.get("debug")),
            progress=self._download_progress,
            date_from=self.cfg.get("date_from", ""),
            date_to=self.cfg.get("date_to", ""),
        )
        self.log(f"⬇️ دانلود کانال ایتا: eitaa.com/{ch}")
        self.log("   (Ctrl+C یا دکمهٔ توقف امن است؛ بعداً ادامه می‌دهد)")
        t0 = time.time()
        self._dl_state["t0"] = t0
        try:
            added = scraper.collect_all(stop_check=self.stopped)
        except ScrapeError as e:
            raise
        # اگر بازه فعال است و پست‌های ذخیره‌شدهٔ قدیمی تاریخ ندارند، یک گذرِ تاریخ بزن
        if f_iso or t_iso:
            missing = sum(1 for i in store.ids_sorted() if not (store.get(i) or {}).get("date_iso"))
            if missing:
                self.log(f"🗓 {missing} پست ذخیره‌شده تاریخ ندارند — به‌روزرسانی تاریخ‌ها …")
                try:
                    upd = scraper.retag_dates(stop_check=self.stopped)
                    self.log(f"✓ تاریخ {upd} پست تکمیل شد.")
                except Exception as e:
                    self.log(f"⚠ به‌روزرسانی تاریخ‌ها انجام نشد: {e}")
        stats = store.stats()
        stats["added"] = added
        stats["elapsed"] = time.time() - t0
        self.progress({"phase": "download", "done": True})
        self.log(f"✅ دانلود تمام شد. مجموع پست‌ها: {stats['total']} (این اجرا: {added})")
        return stats

    def _download_progress(self, p: dict):
        """سرعت دانلود را محاسبه و به progress می‌فرستد."""
        pages = p.get("pages", 0)
        total = p.get("total", 0)
        rate = 0.0
        if pages and self._dl_state.get("t0"):
            rate = total / max(0.001, (time.time() - self._dl_state["t0"])) * 60
        self.progress({"phase": "download", "pages": pages, "total_posts": total,
                       "added": p.get("added", 0), "rate_ppm": rate, "done": False})

    # ---------- upload ----------
    def upload(self, keys) -> dict:
        """آپلود به چند پیام‌رسان (به ترتیب). keys مثل ['telegram','bale']"""
        if not keys:
            raise RuntimeError("هیچ مقصدی فعال نیست — در تنظیمات حداقل یک پیام‌رسان را فعال کن.")
        self.connect()
        store = self._need_store()
        if not store.pending_posts():
            self.log("✓ چیزی برای آپلود نیست — اول دانلود کن.")
            return {}
        f_iso, t_iso, f_lbl, t_lbl = self._date_range()
        results = {}
        for key in keys:
            if self.stopped():
                break
            lbl = PLATFORMS.get(key, {}).get("label", key)
            self.log(f"\n═══════ آپلود به {lbl} ═══════")
            comp = make_composer(key, self.session, self.cfg, log=self.log, prompt=self.prompt)
            self._up_state = {"n": 0, "sum": 0.0}
            try:
                comp.open()
                if not comp.wait_ready(stop_check=self.stopped):
                    self.log(f"⏭ {lbl}: آماده نشد — رد شد.")
                    continue
                tgt = (self.cfg.get("targets") or {}).get(key, "")
                if not comp.open_chat(tgt or "manual"):
                    self.log(f"⏭ {lbl}: چت مقصد باز نشد — رد شد.")
                    continue
                if self.stopped():
                    break
                res = comp.run_all(store, progress=self._upload_progress,
                                   stop_check=self.stopped,
                                   date_from=f_iso, date_to=t_iso,
                                   pause_check=self._pause_check)
                results[key] = res
            except KeyboardInterrupt:
                raise
            except Exception as e:
                self.log(f"✖ {lbl}: {e}")
        return results

    def _upload_progress(self, p: dict):
        """درصد و ETA آپلود را محاسبه می‌کند."""
        if p.get("last_dur"):
            self._up_state["n"] += 1
            self._up_state["sum"] += p["last_dur"]
        avg_post = (self._up_state["sum"] / self._up_state["n"]) if self._up_state["n"] else 3.0
        delay = float(self.cfg.get("delay_seconds", 12))
        per_item = avg_post + (delay if p.get("done", 0) and p["done"] < p.get("total", 0) else 0)
        remaining = max(0, p.get("total", 0) - p.get("done", 0)) * per_item
        rate_txt = f"{60 / per_item:.1f} پست/دقیقه" if per_item > 0 else "—"
        self.progress(dict(p, eta_seconds=remaining, rate=rate_txt))

    # ---------- test ----------
    def test(self, keys) -> dict:
        if not keys:
            raise RuntimeError("هیچ مقصدی فعال نیست.")
        self.connect()
        out = {}
        for key in keys:
            if self.stopped():
                break
            lbl = PLATFORMS.get(key, {}).get("label", key)
            self.log(f"\n═══════ پیام آزمایشی → {lbl} ═══════")
            comp = make_composer(key, self.session, self.cfg, log=self.log, prompt=self.prompt)
            try:
                comp.open()
                if not comp.wait_ready(stop_check=self.stopped):
                    out[key] = False
                    continue
                tgt = (self.cfg.get("targets") or {}).get(key, "")
                if not comp.open_chat(tgt or "manual"):
                    out[key] = False
                    continue
                out[key] = comp.send_test_message()
            except Exception as e:
                self.log(f"✖ {lbl}: {e}")
                out[key] = False
        return out
