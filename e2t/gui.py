# -*- coding: utf-8 -*-
"""پنل مدیریت گرافیکی (Tkinter — بدون وابستگی اضافه، همراه خود پایتون).

نکتهٔ مهم فنی: Playwright باید همیشه در «یک» thread اجرا شود؛ بنابراین همهٔ
عملیات مرورگر در یک رشتهٔ کاریِ دائمی پردازش می‌شوند و رابط کاربری همیشه
روان می‌ماند. ارتباط از طریق صف پیام + دیالوگ‌های مودال برای «کمک اپراتور».
"""
import os
import queue
import sys
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk, messagebox

from .config import load, save, ROOT, GUIDE_PATH
from .core import Pipeline, fmt_eta
from . import jalali
from .platforms import PLATFORMS
from .eitaa_scraper import normalize_channel
from .storage import Store
from . import notify as notify_mod
from . import jobs as jobs_mod
from .report import export_csv
from .tray import Tray

BROWSER_LABELS = [("خودکار (پیشنهادی)", "auto"), ("Google Chrome", "chrome"),
                  ("Microsoft Edge", "edge"), ("Brave", "brave"), ("Chromium", "chromium")]


def _fmt_size(n: float) -> str:
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024:.0f} KB"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load()
        self.q = queue.Queue()
        self.jobs = queue.Queue()
        self.stop_event = threading.Event()
        self.busy = False
        self.pipe = None  # فقط در رشتهٔ کاری ساخته می‌شود
        self._filelog = None
        if self.cfg.get("log_files", True):
            try:
                from .logfile import DailyLog
                self._filelog = DailyLog()
            except Exception:
                self._filelog = None

        root.title("E2T — کپی کانال ایتا به تلگرام / بله / روبیکا (بدون API)")
        root.geometry("920x780")
        root.minsize(840, 700)
        try:
            root.call("tk", "scaling", 1.15)
        except Exception:
            pass

        self._build()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()
        self.root.after(120, self._poll)
        self._refresh_stats()
        # on_quit از thread آیکون سیستم می‌آید → به thread اصلی Tk منتقل می‌شود
        self.tray = Tray(on_show=lambda: self.root.after(0, self.root.deiconify),
                         on_quit=lambda: self.root.after(0, self._real_close),
                         log=lambda m: None)
        if self.cfg.get("minimize_to_tray", True) and Tray.available():
            if self.tray.start():
                self._log("📌 در آیکون سیستم (کنار ساعت) کوچک می‌شود.", "dim")

    # ═════════════════════════ UI building ═════════════════════════
    def _build(self):
        pad = {"padx": 10, "pady": 6}

        # ── تنظیمات ──
        lf = ttk.LabelFrame(self.root, text=" ⚙️ تنظیمات ")
        lf.pack(fill="x", **pad)

        row = ttk.Frame(lf)
        row.pack(fill="x", padx=10, pady=(8, 2))
        ttk.Label(row, text="کانال مبدا ایتا:").pack(side="right")
        self.var_source = tk.StringVar(value=self.cfg.get("source_channel", ""))
        ent = ttk.Entry(row, textvariable=self.var_source, width=28)
        ent.pack(side="right", padx=8)
        ttk.Label(row, text="(نام کانال؛ مثل: mychannel — یعنی eitaa.com/mychannel)",
                  foreground="#777").pack(side="right", padx=4)

        prow = ttk.Frame(lf)
        prow.pack(fill="x", padx=10, pady=(2, 2))
        ttk.Label(prow, text="مقصدها:").pack(side="right")
        self.platform_vars = {}
        self.target_vars = {}
        for key in ("telegram", "bale", "rubika"):
            lbl = PLATFORMS[key]["label"]
            v = tk.BooleanVar(value=bool(self.cfg.get("platforms_enabled", {}).get(key)))
            cb = ttk.Checkbutton(prow, text=lbl, variable=v)
            cb.pack(side="right", padx=(6, 10))
            tv = tk.StringVar(value=(self.cfg.get("targets") or {}).get(key, ""))
            te = ttk.Entry(prow, textvariable=tv, width=18)
            te.pack(side="right", padx=(0, 4))
            self.platform_vars[key] = v
            self.target_vars[key] = tv

        orow = ttk.Frame(lf)
        orow.pack(fill="x", padx=10, pady=(2, 2))
        ttk.Label(orow, text="مکث بین ارسال‌ها:").pack(side="right")
        try:
            _delay0 = max(1, int(self.cfg.get("delay_seconds", 12) or 12))
        except (TypeError, ValueError):
            _delay0 = 12  # مقدار خراب در config.json نباید پنل را از کار بیندازد
        self.var_delay = tk.IntVar(value=_delay0)
        sp = ttk.Spinbox(orow, from_=1, to=600, textvariable=self.var_delay, width=6)
        sp.pack(side="right", padx=8)
        ttk.Label(orow, text="ثانیه (ضد فلود؛ تلگرام ارسال سریع پشت‌سرهم را محدود می‌کند)").pack(side="right")

        ttk.Label(orow, text="   مرورگر:").pack(side="right")
        self.var_browser = tk.StringVar()
        self._browser_map = dict(BROWSER_LABELS)
        self.var_browser.set(BROWSER_LABELS[0][0])
        combo = ttk.Combobox(orow, textvariable=self.var_browser, width=16,
                             values=[lbl for lbl, _ in BROWSER_LABELS], state="readonly")
        combo.pack(side="right", padx=4)
        for lbl, val in BROWSER_LABELS:
            if val == self.cfg.get("browser", "auto"):
                self.var_browser.set(lbl)
        ttk.Label(orow, text="   ", ).pack(side="right")
        self.lbl_stats = ttk.Label(orow, text="", foreground="#555")
        self.lbl_stats.pack(side="right", padx=6)

        # بازهٔ تاریخ شمسی
        drow = ttk.Frame(lf)
        drow.pack(fill="x", padx=10, pady=(2, 8))
        ttk.Label(drow, text="📅 بازهٔ تاریخ شمسی (فقط پست‌های این بازه ارسال می‌شود):").pack(side="right")
        ttk.Label(drow, text="از").pack(side="right")
        self.var_date_from = tk.StringVar(value=self.cfg.get("date_from", "") or "")
        ttk.Entry(drow, textvariable=self.var_date_from, width=12).pack(side="right", padx=4)
        ttk.Label(drow, text="تا").pack(side="right")
        self.var_date_to = tk.StringVar(value=self.cfg.get("date_to", "") or "")
        ttk.Entry(drow, textvariable=self.var_date_to, width=12).pack(side="right", padx=4)
        ttk.Label(drow, text="مثل ۱۴۰۴/۰۷/۰۱ — خالی = بدون محدودیت", foreground="#777").pack(side="right", padx=6)

        # ── تبدیل لینک‌ها و آیدی‌ها ──
        rf = ttk.LabelFrame(self.root, text=" 🔁 تبدیل خودکار لینک‌ها و آیدی‌ها (مثلاً eitaa.com/old → t.me/new یا @old → @new) ")
        rf.pack(fill="x", **pad)
        cols = ("find", "tg", "bl", "rb")
        heads = ("عبارت در متن پست‌ها", "معادل در تلگرام", "معادل در بله", "معادل در روبیکا")
        self.tree = ttk.Treeview(rf, columns=cols, show="headings", height=4, selectmode="browse")
        for c, h in zip(cols, heads):
            self.tree.heading(c, text=h, anchor="e")
        for c, w in zip(cols, (190, 150, 150, 150)):
            self.tree.column(c, width=w, anchor="e", stretch=True)
        self.tree.pack(side="right", fill="x", expand=True, padx=(0, 8), pady=6)
        rbtn = ttk.Frame(rf)
        rbtn.pack(side="left", padx=6, pady=6)
        ttk.Button(rbtn, text="➕ افزودن", width=12, command=self._repl_add).pack(pady=2)
        ttk.Button(rbtn, text="✏️ ویرایش", width=12, command=self._repl_edit).pack(pady=2)
        ttk.Button(rbtn, text="🗑 حذف", width=12, command=self._repl_del).pack(pady=2)
        self._repl_rows = []
        self._reload_repl()

        # ── امکانات پیشرفته ──
        af2 = ttk.LabelFrame(self.root, text=" ⚙️ امکانات پیشرفته (سیاست متن، سقف‌ها، نگهبان) ")
        af2.pack(fill="x", **pad)

        row1 = ttk.Frame(af2)
        row1.pack(fill="x", padx=10, pady=(6, 2))
        self.var_dry = tk.BooleanVar(value=bool(self.cfg.get("dry_run", False)))
        ttk.Checkbutton(row1, text="🧪 شبیه‌سازی (بدون ارسال واقعی)",
                        variable=self.var_dry).pack(side="right", padx=6)
        self.var_rich = tk.BooleanVar(value=bool(self.cfg.get("rich_paste", True)))
        ttk.Checkbutton(row1, text="✍️ حفظ بولد/لینک",
                        variable=self.var_rich).pack(side="right", padx=6)
        self.var_compress = tk.BooleanVar(value=bool(self.cfg.get("compress_media", False)))
        ttk.Checkbutton(row1, text="🗜 فشرده‌سازی رسانهٔ بزرگ",
                        variable=self.var_compress).pack(side="right", padx=6)
        ttk.Label(row1, text="از").pack(side="right", padx=(14, 2))
        self.var_comp_max = tk.StringVar(value=str(self.cfg.get("compress_max_mb", 20)))
        ttk.Entry(row1, textvariable=self.var_comp_max, width=5).pack(side="right")
        ttk.Label(row1, text="MB").pack(side="right", padx=(2, 6))

        row2 = ttk.Frame(af2)
        row2.pack(fill="x", padx=10, pady=2)
        ttk.Label(row2, text="📝 امضا/واترمارک:").pack(side="right")
        self.var_watermark = tk.StringVar(value=self.cfg.get("watermark", "") or "")
        ttk.Entry(row2, textvariable=self.var_watermark).pack(side="right", fill="x", expand=True, padx=6)
        ttk.Label(row2, text="متغیرها: {channel} {date} {time} {views} {id} {url}",
                  foreground="#777").pack(side="right")

        row3 = ttk.Frame(af2)
        row3.pack(fill="x", padx=10, pady=2)
        ttk.Label(row3, text="🔎 شامل:").pack(side="right")
        self.var_kw_inc = tk.StringVar(value=self.cfg.get("keywords_include", "") or "")
        ttk.Entry(row3, textvariable=self.var_kw_inc).pack(side="right", fill="x", expand=True, padx=4)
        ttk.Label(row3, text="مستثنی:").pack(side="right", padx=(8, 0))
        self.var_kw_exc = tk.StringVar(value=self.cfg.get("keywords_exclude", "") or "")
        ttk.Entry(row3, textvariable=self.var_kw_exc).pack(side="right", fill="x", expand=True, padx=4)
        self.var_kw_mode = tk.StringVar(value="regex" if self.cfg.get("keyword_mode") == "regex" else "ساده")
        ttk.Combobox(row3, textvariable=self.var_kw_mode, values=["ساده", "regex"],
                     width=7, state="readonly").pack(side="right", padx=4)

        row4 = ttk.Frame(af2)
        row4.pack(fill="x", padx=10, pady=2)
        ttk.Label(row4, text="🧹 حذف الگو (regex، با «;;» جدا):").pack(side="right")
        self.var_strip = tk.StringVar(value=self.cfg.get("strip_patterns", "") or "")
        ttk.Entry(row4, textvariable=self.var_strip).pack(side="right", fill="x", expand=True, padx=6)

        row5 = ttk.Frame(af2)
        row5.pack(fill="x", padx=10, pady=2)
        ttk.Label(row5, text="🛑 سقف روزانه:").pack(side="right")
        self.var_daily_cap = tk.StringVar(value=str(self.cfg.get("daily_cap", 0)))
        ttk.Entry(row5, textvariable=self.var_daily_cap, width=5).pack(side="right", padx=3)
        ttk.Label(row5, text="هر فایل تا:").pack(side="right", padx=(10, 0))
        self.var_max_media = tk.StringVar(value=str(self.cfg.get("max_media_mb", 0)))
        ttk.Entry(row5, textvariable=self.var_max_media, width=5).pack(side="right", padx=3)
        ttk.Label(row5, text="MB | کل اجرا تا:").pack(side="right", padx=(6, 0))
        self.var_max_total = tk.StringVar(value=str(self.cfg.get("max_total_mb", 0)))
        ttk.Entry(row5, textvariable=self.var_max_total, width=5).pack(side="right", padx=3)
        ttk.Label(row5, text="MB  (۰=بدون سقف)", foreground="#777").pack(side="right")

        row6b = ttk.Frame(af2)
        row6b.pack(fill="x", padx=10, pady=2)
        ttk.Label(row6b, text="⏱ حداکثر انتظار تأیید آپلود هر پست:").pack(side="right")
        self.var_upload_timeout = tk.StringVar(value=str(self.cfg.get("upload_timeout", 600)))
        ttk.Entry(row6b, textvariable=self.var_upload_timeout, width=6).pack(side="right", padx=4)
        ttk.Label(row6b, text="ثانیه (ویدیوی سنگین/ایترنت کند) — تا تأیید نشود پست بعدی شروع نمی‌شود",
                  foreground="#777").pack(side="right", padx=4)

        row6 = ttk.Frame(af2)
        row6.pack(fill="x", padx=10, pady=(2, 8))
        self.var_watch = tk.BooleanVar(value=bool(self.cfg.get("watch_mode", False)))
        ttk.Checkbutton(row6, text="⏱ نگهبان/زمان‌بندی",
                        variable=self.var_watch).pack(side="right", padx=6)
        ttk.Label(row6, text="هر").pack(side="right")
        self.var_watch_interval = tk.StringVar(value=str(self.cfg.get("watch_interval_minutes", 15)))
        ttk.Entry(row6, textvariable=self.var_watch_interval, width=4).pack(side="right", padx=3)
        ttk.Label(row6, text="دقیقه | ساعت اجرا:").pack(side="right", padx=(4, 0))
        self.var_schedule = tk.StringVar(value=self.cfg.get("schedule_at", "") or "")
        ttk.Entry(row6, textvariable=self.var_schedule, width=6).pack(side="right", padx=3)
        ttk.Label(row6, text="مثل ۰۲:۳۰ (خالی=هر X دقیقه)", foreground="#777").pack(side="right")

        # ── عملیات ──
        af = ttk.LabelFrame(self.root, text=" 🎮 عملیات ")
        af.pack(fill="x", **pad)
        self.btns = {}
        def add_btn(frame, key, text, cmd, col):
            b = ttk.Button(frame, text=text, command=cmd, width=22)
            b.grid(row=0, column=col, padx=6, pady=8)
            self.btns[key] = b
        add_btn(af, "connect", "🔌 اتصال به مرورگر", self.on_connect, 0)
        add_btn(af, "download", "⬇️ دانلود کانال ایتا", self.on_download, 1)
        add_btn(af, "upload", "⬆️ آپلود به مقصدها", self.on_upload, 2)
        add_btn(af, "full", "🚀 اجرای کامل", self.on_full, 3)
        r2 = ttk.Frame(af)
        r2.grid(row=1, column=0, columnspan=4, pady=(0, 8))
        add_btn(r2, "test", "✉️ پیام آزمایشی", self.on_test, 0)
        add_btn(r2, "stop", "⏹ توقف امن", self.on_stop, 1)
        add_btn(r2, "save", "💾 ذخیرهٔ تنظیمات", self.on_save, 2)
        add_btn(r2, "guide", "📖 راهنمای کامل", self.on_guide, 3)
        self.btns["stop"].state(["disabled"])
        r3 = ttk.Frame(af)
        r3.grid(row=2, column=0, columnspan=4, pady=(0, 8))
        add_btn(r3, "pause", "⏯ توقف/ادامه", self.on_pause, 0)
        add_btn(r3, "watch", "⏱ نگهبان/زمان‌بندی", self.on_watch, 1)
        add_btn(r3, "csv", "📤 خروجی CSV", self.on_csv, 2)
        add_btn(r3, "jobs", "💼 مشاغل", self.on_jobs, 3)
        r4 = ttk.Frame(af)
        r4.grid(row=3, column=0, columnspan=4, pady=(0, 8))
        add_btn(r4, "select", "📋 انتخاب پست‌ها (ارسال فقط تیک‌خورده‌ها)", self.on_select_posts, 0)
        add_btn(r4, "reset", "🧹 ریست حافظهٔ ذخیرهٔ کانال", self.on_reset_memory, 1)

        # ── پیشرفت ──
        pf = ttk.LabelFrame(self.root, text=" 📈 پیشرفت ")
        pf.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(pf, maximum=100)
        self.progress.pack(fill="x", padx=10, pady=(8, 4))
        self.lbl_percent = ttk.Label(pf, text="—", font=("Segoe UI", 11, "bold"))
        self.lbl_percent.pack(side="right", padx=10)
        self.lbl_eta = ttk.Label(pf, text="زمان تخمینی: —", foreground="#333")
        self.lbl_eta.pack(side="left", padx=10)
        self.lbl_info = ttk.Label(pf, text="آماده", foreground="#555")
        self.lbl_info.pack(side="bottom", padx=10, pady=(0, 6))

        # ── گزارش ──
        gf = ttk.LabelFrame(self.root, text=" 📋 گزارش ")
        gf.pack(fill="both", expand=True, **pad)
        self.txt = tk.Text(gf, height=14, state="disabled", wrap="word",
                           font=("Segoe UI", 9), background="#111", foreground="#ddd",
                           insertbackground="#ddd")
        sb = ttk.Scrollbar(gf, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="left", fill="y")
        self.txt.pack(side="right", fill="both", expand=True, padx=(0, 4), pady=4)
        for tag, color in (("ok", "#4caf50"), ("err", "#ff6b6b"),
                           ("warn", "#ffb74d"), ("dim", "#9e9e9e")):
            self.txt.tag_configure(tag, foreground=color)

        # ── نوار وضعیت ──
        self.lbl_status = ttk.Label(self.root, text="برای شروع: مقصدها را تیک بزن → «اجرای کامل»",
                                    relief="sunken", anchor="e")
        self.lbl_status.pack(fill="x", side="bottom")

    # ═════════════════════════ queue / worker ═════════════════════════
    def _log(self, msg, tag=None):
        self.q.put(("log", msg, tag))
        fl = getattr(self, "_filelog", None)
        if fl is not None:
            try:
                fl(msg)
            except Exception:
                pass

    def _progress(self, p):
        self.q.put(("progress", p, None))

    def _prompt(self, spec):
        box = {"spec": spec, "event": threading.Event(), "result": False}
        self.q.put(("prompt", box, None))
        box["event"].wait()
        return box["result"]

    def _worker_loop(self):
        while True:
            fn = self.jobs.get()
            try:
                fn()
            except Exception as e:
                self._log(f"✖ خطا: {e}", "err")
                if self.cfg.get("debug"):
                    self._log(traceback.format_exc(), "dim")
            finally:
                self.q.put(("done", None, None))

    def _get_pipe(self) -> Pipeline:
        if self.pipe is None:
            self.pipe = Pipeline(self.cfg, log=self._log, progress=self._progress,
                                 prompt=self._prompt, stop_event=self.stop_event)
        else:
            self.pipe.cfg = self.cfg
        return self.pipe

    def _poll(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "log":
                    self._append_log(a, b)
                elif kind == "progress":
                    self._on_progress(a)
                elif kind == "prompt":
                    self._show_prompt(a)
                elif kind == "refresh":
                    self._refresh_stats()
                elif kind == "done":
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    # ═════════════════════════ logging ═════════════════════════
    def _append_log(self, msg, tag=None):
        self.txt.configure(state="normal")
        ts = time.strftime("%H:%M:%S")
        self.txt.insert("end", f"[{ts}] ", "dim")
        self.txt.insert("end", msg + "\n", tag or ())
        self.txt.see("end")
        self.txt.configure(state="disabled")

    # ═════════════════════════ progress ═════════════════════════
    def _on_progress(self, p):
        phase = p.get("phase")
        if phase == "download":
            if p.get("done"):
                self.progress.stop()
                self.progress.configure(mode="determinate", value=100)
                self.lbl_percent.config(text="۱۰۰٪")
                self.lbl_eta.config(text="زمان تخمینی: تمام شد")
                return
            self.progress.configure(mode="indeterminate")
            self.progress.start(80)
            self.lbl_percent.config(text="⏳")
            rate = p.get("rate_ppm") or 0
            self.lbl_info.config(
                text=f"صفحهٔ {p.get('pages', 0)} — {p.get('total_posts', 0)} پست ذخیره‌شده "
                     f"— سرعت ~{rate:.0f} پست/دقیقه")
            self.lbl_eta.config(text="زمان تخمینی: برای دانلود، تعداد کل پست‌ها از پیش مشخص نیست "
                                     "(وقتی به اول کانال برسیم تمام می‌شود)")
        elif phase == "upload":
            total = p.get("total", 0) or 0
            done = p.get("done", 0)
            self.progress.configure(mode="determinate")
            try:
                self.progress.stop()
            except Exception:
                pass
            pct = int(done * 100 / total) if total else 0
            self.progress.configure(value=pct)
            self.lbl_percent.config(text=f"{pct}٪")
            self.lbl_eta.config(text=f"زمان تخمینی باقی‌مانده: {fmt_eta(p.get('eta_seconds'))} "
                                     f"({p.get('rate','—')})")
            self.lbl_info.config(text=f"{p.get('platform','')}: پست {done} از {total} "
                                      f"— ارسال‌شده: {p.get('sent',0)} — رد‌شده: {p.get('skipped',0)}")

    # ═════════════════════════ prompt dialog ═════════════════════════
    def _show_prompt(self, box):
        spec = box["spec"]
        kind = spec.get("kind")
        dlg = tk.Toplevel(self.root)
        dlg.title({"login": "ورود لازم است", "open_chat": "باز کردن چت مقصد",
                   "rescue": "ارسال دستی این پست"}.get(kind, "نیاز به کمک تو"))
        dlg.configure(padx=16, pady=12)
        dlg.transient(self.root)
        dlg.grab_set()

        head = {"login": "🔐", "open_chat": "🎯", "rescue": "🆘"}.get(kind, "⚠️")
        ttk.Label(dlg, text=f"{head} [{spec.get('platform','')}]", font=("Segoe UI", 12, "bold")).pack(anchor="e", pady=(0, 6))
        ttk.Label(dlg, text=spec.get("text", ""), wraplength=460, justify="right").pack(anchor="e", pady=4)

        cap = spec.get("caption") or ""
        if cap:
            ttk.Label(dlg, text="کپشن/متن (کپی کن):", foreground="#555").pack(anchor="e", pady=(8, 2))
            t = tk.Text(dlg, height=8, width=58, wrap="word", font=("Segoe UI", 9))
            t.insert("1.0", cap)
            t.configure(state="disabled")
            t.pack(pady=2)
        files = spec.get("files") or []
        if files:
            ttk.Label(dlg, text=f"فایل‌ها ({len(files)}):", foreground="#555").pack(anchor="e", pady=(8, 2))
            for f in files[:6]:
                ttk.Label(dlg, text=f"📎 {os.path.basename(f)}", foreground="#333").pack(anchor="e")
            if len(files) > 6:
                ttk.Label(dlg, text=f"… و {len(files)-6} فایل دیگر", foreground="#777").pack(anchor="e")

        btns = ttk.Frame(dlg)
        btns.pack(pady=10)

        def finish(result):
            box["result"] = result
            box["event"].set()
            dlg.grab_release()
            dlg.destroy()

        if kind == "login":
            ttk.Button(btns, text="✅ وارد شدم — ادامه", command=lambda: finish(True)).pack(side="right", padx=6)
            ttk.Button(btns, text="انصراف", command=lambda: finish(False)).pack(side="right", padx=6)
        elif kind == "open_chat":
            ttk.Button(btns, text="✅ باز شد — ادامه", command=lambda: finish(True)).pack(side="right", padx=6)
            ttk.Button(btns, text="⏭ رد کردن این مقصد", command=lambda: finish(False)).pack(side="right", padx=6)
        else:  # rescue
            ttk.Button(btns, text="✅ فرستادم — ادامه", command=lambda: finish(True)).pack(side="right", padx=6)
            ttk.Button(btns, text="⏭ رد کردن این پست", command=lambda: finish(False)).pack(side="right", padx=6)

        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        dlg.focus_force()

    # ═════════════════════════ replacements editor ═════════════════════════
    def _reload_repl(self):
        self._repl_rows = []
        for r in (self.cfg.get("replacements") or []):
            to = r.get("to") or {}
            self._repl_rows.append((r.get("find", ""), to.get("telegram", ""),
                                    to.get("bale", ""), to.get("rubika", "")))
        self.tree.delete(*self.tree.get_children())
        for row in self._repl_rows:
            self.tree.insert("", "end", values=row)

    def _repl_dialog(self, values=None):
        vals = list(values or ("", "", "", ""))
        dlg = tk.Toplevel(self.root)
        dlg.title("قانون تبدیل")
        dlg.configure(padx=14, pady=10)
        dlg.transient(self.root)
        dlg.grab_set()
        ents = []
        labels = ("عبارت در متن پست‌ها (لینک یا @آیدی):",
                  "معادل در تلگرام (مثل t.me/new یا @new):",
                  "معادل در بله (لینک/آیدی دلخواه):",
                  "معادل در روبیکا (لینک/آیدی دلخواه):")
        for i, (lbl, v) in enumerate(zip(labels, vals)):
            ttk.Label(dlg, text=lbl).pack(anchor="e", pady=(6, 0))
            e = ttk.Entry(dlg, width=52)
            e.insert(0, v or "")
            e.pack(anchor="e", pady=1)
            ents.append(e)

        out = []

        def ok():
            f = ents[0].get().strip()
            if not f:
                messagebox.showwarning("خالی است", "«عبارت در متن» نمی‌تواند خالی باشد.", parent=dlg)
                return
            out.append((f, ents[1].get().strip(), ents[2].get().strip(), ents[3].get().strip()))
            dlg.destroy()

        ttk.Button(dlg, text="✅ ثبت", command=ok).pack(side="right", padx=6, pady=10)
        ttk.Button(dlg, text="انصراف", command=dlg.destroy).pack(side="right", padx=6, pady=10)
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.focus_force()
        self.root.wait_window(dlg)
        return out[0] if out else None

    def _repl_add(self):
        row = self._repl_dialog()
        if row:
            self._repl_rows.append(row)
            self.tree.insert("", "end", values=row)
            self._collect()

    def _repl_edit(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("انتخاب نشد", "یک ردیف را از جدول انتخاب کن.")
            return
        idx = self.tree.index(sel[0])
        row = self._repl_dialog(self._repl_rows[idx])
        if row:
            self._repl_rows[idx] = row
            self.tree.item(sel[0], values=row)
            self._collect()

    def _repl_del(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("انتخاب نشد", "یک ردیف را از جدول انتخاب کن.")
            return
        idx = self.tree.index(sel[0])
        del self._repl_rows[idx]
        self.tree.delete(sel[0])
        self._collect()

    # ═════════════════════════ settings helpers ═════════════════════════
    def _collect(self):
        c = self.cfg
        c["source_channel"] = normalize_channel(self.var_source.get())
        en = {}
        tg = {}
        for key in ("telegram", "bale", "rubika"):
            en[key] = bool(self.platform_vars[key].get())
            t = self.target_vars[key].get().strip().lstrip("@")
            tg[key] = "" if t.lower() in ("manual", "") else t
        c["platforms_enabled"] = en
        c["targets"] = tg
        c["delay_seconds"] = 12
        try:
            c["delay_seconds"] = max(1, int(self.var_delay.get() or 12))
        except Exception:
            pass
        c["browser"] = self._browser_map.get(self.var_browser.get(), "auto")
        c["date_from"] = jalali.norm_digits(self.var_date_from.get())
        c["date_to"] = jalali.norm_digits(self.var_date_to.get())
        c["replacements"] = [
            {"find": r[0], "to": {"telegram": r[1], "bale": r[2], "rubika": r[3]}}
            for r in self._repl_rows if r and r[0]
        ]
        c["dry_run"] = bool(self.var_dry.get())
        c["rich_paste"] = bool(self.var_rich.get())
        c["compress_media"] = bool(self.var_compress.get())
        try:
            c["compress_max_mb"] = max(1, int(float(self.var_comp_max.get() or 20)))
        except Exception:
            pass
        c["watermark"] = self.var_watermark.get().strip()
        c["keywords_include"] = self.var_kw_inc.get().strip()
        c["keywords_exclude"] = self.var_kw_exc.get().strip()
        c["keyword_mode"] = "regex" if self.var_kw_mode.get() == "regex" else "simple"
        c["strip_patterns"] = self.var_strip.get().strip()
        for key, var in (("daily_cap", self.var_daily_cap),
                         ("max_media_mb", self.var_max_media),
                         ("max_total_mb", self.var_max_total)):
            try:
                c[key] = max(0, int(float(var.get() or 0)))
            except Exception:
                pass
        try:
            c["upload_timeout"] = max(10, int(float(self.var_upload_timeout.get() or 600)))
        except Exception:
            pass
        c["watch_mode"] = bool(self.var_watch.get())
        try:
            c["watch_interval_minutes"] = max(1, int(self.var_watch_interval.get() or 15))
        except Exception:
            pass
        c["schedule_at"] = self.var_schedule.get().strip()
        save(c)
        return c

    def _selected_keys(self) -> list:
        return [k for k in ("telegram", "bale", "rubika") if self.platform_vars[k].get()]

    def _validate(self, require_targets: bool = True) -> bool:
        c = self._collect()
        if not c["source_channel"]:
            messagebox.showwarning("کانال مبدا", "نام کانال مبدا ایتا را بنویس.\nمثلاً: mychannel")
            return False
        # دانلود به مقصدی نیاز ندارد؛ آپلود/تست/نگهبان حداقل یک مقصد می‌خواهند
        if require_targets and not self._selected_keys():
            messagebox.showwarning("مقصدها", "حداقل یک پیام‌رسان مقصد را تیک بزن.")
            return False
        for lbl, v in (("از", c["date_from"]), ("تا", c["date_to"])):
            if v and jalali.parse_jdate(v) is None:
                messagebox.showerror(
                    "تاریخ نامعتبر",
                    f"تاریخِ «{lbl}» درست نیست: {v}\nفرمت درست مثل: ۱۴۰۴/۰۷/۰۱")
                return False
        sch = c.get("schedule_at", "")
        if sch:
            from .schedule import parse_hhmm
            if parse_hhmm(sch) is None:
                messagebox.showerror("ساعت نامعتبر",
                                     f"«{sch}» درست نیست. مثل: ۰۲:۳۰")
                return False
        return True

    def _set_busy(self, busy: bool):
        self.busy = busy
        for k, b in self.btns.items():
            if k == "stop":
                b.state(["!disabled"] if busy else ["disabled"])
            elif k == "pause":
                b.state(["!disabled"])  # همیشه فعال (مکث وسط اجرا)
            else:
                b.state(["disabled"] if busy else ["!disabled"])
        self.lbl_status.config(
            text="در حال اجرا… (برای توقف امن، «⏹ توقف امن» را بزن)" if busy else "آماده")

    def _refresh_stats(self):
        ch = normalize_channel(self.cfg.get("source_channel", ""))
        if not ch:
            return
        try:
            s = Store(ch).stats()
            self.lbl_stats.config(
                text=f"📥 ذخیره‌شده: {s['total']} پست ({_fmt_size(s['media_bytes'])}) — آمادهٔ آپلود: {s['downloaded'] + s['new']} — ارسال‌شده: {s['posted']}")
        except Exception:
            pass

    # ═════════════════════════ actions ═════════════════════════
    def _submit(self, fn):
        if self.busy:
            messagebox.showinfo("مشغول", "یک عملیات در حال اجراست؛ اول توقفش بده یا صبر کن.")
            return
        self.stop_event.clear()
        self._set_busy(True)
        self.jobs.put(fn)

    def on_connect(self):
        self._log("… درخواست اتصال به مرورگر ثبت شد؛ چند ثانیه صبر کن.", "dim")
        try:
            self._collect()

            def job():
                name = self._get_pipe().connect()
                self._log(f"✅ مرورگر ({name}) آماده است.", "ok")
            self._submit(job)
        except Exception as e:
            self._log(f"✖ خطا در اتصال: {e}", "err")
            self._log(traceback.format_exc(), "dim")

    def on_download(self):
        if not self._validate(require_targets=False):
            return
        def job():
            try:
                self._get_pipe().download()
                self._log("تمام شد — الان می‌توانی «آپلود» یا «اجرای کامل» بزنی.", "ok")
            except Exception as e:
                self._log(f"✖ دانلود: {e}", "err")
            finally:
                self.q.put(("refresh", None, None))  # از thread کاری → امن
        self._submit(job)

    def on_upload(self):
        if not self._validate():
            return
        keys = self._selected_keys()
        def job():
            try:
                self._get_pipe().upload(keys)
            except Exception as e:
                self._log(f"✖ آپلود: {e}", "err")
            finally:
                self.q.put(("refresh", None, None))  # از thread کاری → امن
        self._submit(job)

    def on_full(self):
        if not self._validate():
            return
        keys = self._selected_keys()
        def job():
            try:
                p = self._get_pipe()
                p.download()
                if not self.stop_event.is_set():
                    p.upload(keys)
                if not self.stop_event.is_set():
                    notify_mod.notify("E2T", "اجرای کامل تمام شد ✓")
            except Exception as e:
                self._log(f"✖ اجرای کامل: {e}", "err")
            finally:
                self.q.put(("refresh", None, None))  # از thread کاری → امن
        self._submit(job)

    def on_test(self):
        if not self._validate():
            return
        keys = self._selected_keys()
        def job():
            try:
                self._get_pipe().test(keys)
            except Exception as e:
                self._log(f"✖ تست: {e}", "err")
        self._submit(job)

    def on_stop(self):
        self.stop_event.set()
        self._log("⏹ درخواست توقف — بعد از پست/صفحهٔ فعلی متوقف می‌شود (وضعیت ذخیره است).", "warn")

    def on_pause(self):
        if not self.pipe:
            self._log("هنوز عملیاتی در جریان نیست.", "warn")
            return
        if self.pipe.paused:
            self.pipe.resume()
        else:
            self.pipe.pause()

    def on_csv(self):
        c = self._collect()
        ch = c.get("source_channel")
        if not ch:
            messagebox.showinfo("خروجی CSV", "اول نام کانال مبدا را بنویس.")
            return
        try:
            store = Store(ch, base_dir=ROOT / "data")
            path = ROOT / "data" / f"report_{ch}_{time.strftime('%Y%m%d_%H%M')}.csv"
            n = export_csv(store, path)
            self._log(f"📤 گزارش ذخیره شد: {path} ({n} پست)", "ok")
            try:
                if hasattr(os, "startfile"):
                    os.startfile(str(path))
            except Exception:
                pass
        except Exception as e:
            self._log(f"✖ خروجی CSV: {e}", "err")

    def on_reset_memory(self):
        """پاک‌کردن حافظهٔ ذخیرهٔ کانال (پست‌ها/رسانه‌ها/وضعیت‌ها) با تأیید."""
        if self.busy:
            messagebox.showinfo("مشغول", "اول عملیات در جریان را تمام کن.")
            return
        try:
            c = self._collect()
        except Exception:
            c = self.cfg
        ch = normalize_channel(c.get("source_channel") or "")
        if not ch:
            messagebox.showinfo("ریست حافظه", "اول نام کانال مبدا را بنویس.")
            return
        try:
            n = Store(ch, base_dir=ROOT / "data").stats()["total"]
        except Exception:
            n = 0
        if not n:
            messagebox.showinfo("ریست حافظه",
                                f"برای «{ch}» چیزی ذخیره نشده؛ چیزی برای پاک کردن نیست.")
            return
        ans = messagebox.askyesno(
            "ریست حافظهٔ ذخیرهٔ کانال",
            f"حافظهٔ ذخیرهٔ «{ch}» پاک شود؟\n\n"
            f"• {n} پست ذخیره‌شده + رسانه‌ها + وضعیت ارسال‌ها حذف می‌شود.\n"
            "• خودِ کانال مبدا و تنظیمات پنل پاک نمی‌شود.\n\n"
            "بعد از پاک‌کردن، «⬇️ دانلود کانال ایتا» را بزن تا دوباره از اول جمع شود.",
            icon="warning")
        if not ans:
            return
        try:
            from .storage import reset_channel_memory
            if reset_channel_memory(ch, ROOT / "data"):
                self._log(f"🧹 حافظهٔ ذخیرهٔ «{ch}» پاک شد ({n} پست حذف شد).", "ok")
                self._refresh_stats()
            else:
                messagebox.showerror("ریست حافظه", "پاک کردن ممکن نشد — دوباره تلاش کن.")
        except Exception as e:
            messagebox.showerror("ریست حافظه", f"خطا: {e}")

    def on_select_posts(self):
        c = self._collect()
        ch = c.get("source_channel")
        if not ch:
            messagebox.showinfo("انتخاب پست‌ها", "اول نام کانال مبدا را بنویس.")
            return
        store = Store(ch, base_dir=ROOT / "data")
        ids = store.ids_sorted()
        if not ids:
            messagebox.showinfo("انتخاب پست‌ها", "هنوز پستی دانلود نشده است.")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"📋 انتخاب پست‌ها — {ch} (فقط تیک‌خورده‌ها ارسال می‌شود)")
        dlg.geometry("720x460")
        dlg.transient(self.root)
        dlg.grab_set()

        cols = ("tick", "id", "date", "type", "text")
        tree = ttk.Treeview(dlg, columns=cols, show="headings", selectmode="browse")
        for col, head, w in (("tick", "✓", 40), ("id", "شناسه", 60),
                             ("date", "تاریخ", 90), ("type", "نوع", 80),
                             ("text", "متن", 380)):
            tree.heading(col, text=head, anchor="e")
            tree.column(col, width=w, anchor="e", stretch=(col == "text"))
        tree.pack(side="top", fill="both", expand=True, padx=8, pady=(8, 4))

        sel = {i: bool((store.get(i) or {}).get("selected", True)) for i in ids}
        from .report import infer_type

        def refresh():
            tree.delete(*tree.get_children())
            for i in ids:
                m = store.get(i) or {}
                tree.insert("", "end", iid=i, values=(
                    "☑" if sel.get(i, True) else "☐", i,
                    m.get("date_jalali") or "", infer_type(m),
                    (m.get("text") or "").replace("\n", " ")[:70]))

        def toggle(_e=None):
            cur = tree.selection()
            if cur:
                sel[cur[0]] = not sel.get(cur[0], True)
                refresh()
                tree.selection_set(cur[0])

        def set_all(v):
            for i in ids:
                sel[i] = v
            refresh()

        def do_save():
            for i in ids:
                store.data["messages"][str(i)]["selected"] = bool(sel.get(i, True))
            store.save()
            n_off = sum(1 for v in sel.values() if not v)
            self._log(f"📋 انتخاب ذخیره شد — {n_off} پست کنار گذاشته می‌شود.", "ok")
            dlg.destroy()

        tree.bind("<Double-1>", toggle)
        btns = ttk.Frame(dlg)
        btns.pack(side="bottom", fill="x", padx=8, pady=8)
        ttk.Button(btns, text="☑ همه", width=10, command=lambda: set_all(True)).pack(side="right", padx=4)
        ttk.Button(btns, text="☐ هیچ", width=10, command=lambda: set_all(False)).pack(side="right", padx=4)
        ttk.Button(btns, text="✅ ذخیره", width=12, command=do_save).pack(side="right", padx=4)
        ttk.Button(btns, text="انصراف", width=10, command=dlg.destroy).pack(side="right", padx=4)
        ttk.Label(btns, text="برای تیک/لغو تیک، روی ردیف دوبار کلیک کن.",
                  foreground="#777").pack(side="left", padx=6)
        refresh()

    def on_jobs(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("💼 پروفایل‌های شغلی (چند کانال/بازه)")
        dlg.configure(padx=12, pady=10)
        dlg.transient(self.root)
        dlg.grab_set()

        frm = ttk.Frame(dlg)
        frm.pack(fill="both", expand=True)
        lb = tk.Listbox(frm, width=52, height=8)
        lb.pack(side="right", fill="both", expand=True)

        def refresh():
            lb.delete(0, "end")
            for nm in jobs_mod.job_names(self._collect()):
                lb.insert("end", nm)
        refresh()

        side = ttk.Frame(frm)
        side.pack(side="left", fill="y", padx=(0, 10))
        name_var = tk.StringVar()
        ttk.Label(side, text="نام شغل:").pack(anchor="e")
        ttk.Entry(side, textvariable=name_var, width=24).pack(anchor="e", pady=2)

        def sel():
            i = lb.curselection()
            return i[0] if i else None

        def do_save():
            i = sel()
            idx = jobs_mod.save_job(self._collect(),
                                    i if i is not None else len(self._collect().get("jobs") or []),
                                    name_var.get())
            self._collect()
            refresh()
            self._log(f"💼 شغل «{name_var.get() or idx+1}» ذخیره شد.", "ok")

        def do_load():
            i = sel()
            if i is None:
                return
            try:
                jobs_mod.load_job(self._collect(), i)
                self._apply_cfg_to_ui()
                self._collect()
                self._log(f"📂 شغل بارگذاری شد: {jobs_mod.job_names(self._collect())[i]}", "ok")
            except Exception as e:
                messagebox.showerror("شغل", str(e), parent=dlg)

        def do_del():
            i = sel()
            if i is None:
                return
            jobs_mod.delete_job(self._collect(), i)
            self._collect()
            refresh()

        def do_run():
            i = sel()
            if i is None:
                return
            do_load()
            dlg.destroy()
            self.on_full()

        ttk.Button(side, text="💾 ذخیرهٔ فعلی", width=20, command=do_save).pack(pady=3)
        ttk.Button(side, text="📂 بارگذاری", width=20, command=do_load).pack(pady=3)
        ttk.Button(side, text="🗑 حذف", width=20, command=do_del).pack(pady=3)
        ttk.Button(side, text="▶ اجرای این شغل", width=20, command=do_run).pack(pady=3)
        ttk.Button(side, text="بستن", width=20, command=dlg.destroy).pack(pady=10)

    def _apply_cfg_to_ui(self):
        c = self.cfg
        self.var_source.set(c.get("source_channel", "") or "")
        for key in ("telegram", "bale", "rubika"):
            self.platform_vars[key].set(bool((c.get("platforms_enabled") or {}).get(key)))
            self.target_vars[key].set((c.get("targets") or {}).get(key, "") or "")
        try:
            self.var_delay.set(int(c.get("delay_seconds", 12)))
        except Exception:
            pass
        for lbl, val in BROWSER_LABELS:
            if val == c.get("browser", "auto"):
                self.var_browser.set(lbl)
        self.var_date_from.set(c.get("date_from", "") or "")
        self.var_date_to.set(c.get("date_to", "") or "")
        self.var_dry.set(bool(c.get("dry_run", False)))
        self.var_rich.set(bool(c.get("rich_paste", True)))
        self.var_compress.set(bool(c.get("compress_media", False)))
        self.var_comp_max.set(str(c.get("compress_max_mb", 20)))
        self.var_watermark.set(c.get("watermark", "") or "")
        self.var_kw_inc.set(c.get("keywords_include", "") or "")
        self.var_kw_exc.set(c.get("keywords_exclude", "") or "")
        self.var_kw_mode.set("regex" if c.get("keyword_mode") == "regex" else "ساده")
        self.var_strip.set(c.get("strip_patterns", "") or "")
        self.var_daily_cap.set(str(c.get("daily_cap", 0)))
        self.var_max_media.set(str(c.get("max_media_mb", 0)))
        self.var_max_total.set(str(c.get("max_total_mb", 0)))
        self.var_upload_timeout.set(str(c.get("upload_timeout", 600)))
        self.var_watch.set(bool(c.get("watch_mode", False)))
        self.var_watch_interval.set(str(c.get("watch_interval_minutes", 15)))
        self.var_schedule.set(c.get("schedule_at", "") or "")
        self._reload_repl()

    def on_watch(self):
        if not self._validate():
            return
        c = self._collect()
        keys = self._selected_keys()
        interval = int(c.get("watch_interval_minutes", 15) or 15)
        sched = (c.get("schedule_at") or "").strip()

        def job():
            from datetime import datetime
            from .schedule import next_run, parse_hhmm
            p = self._get_pipe()
            self._log("⏱ نگهبان روشن — هر بار دانلود+آپلود، تا زمان «توقف امن».", "ok")
            while not self.stop_event.is_set():
                try:
                    p.download()
                    if self.stop_event.is_set():
                        break
                    p.upload(keys)
                    self.q.put(("refresh", None, None))  # از thread کاری → امن
                    notify_mod.notify("E2T", "یک دورهٔ نگهبان با موفقیت تمام شد ✓")
                    self._log("✓ یک دوره تمام شد.", "ok")
                except Exception as e:
                    self._log(f"✖ نگهبان: {e}", "err")
                if self.stop_event.is_set():
                    break
                if sched and parse_hhmm(sched):
                    target = next_run(datetime.now(), sched)
                    self._log(f"⏰ اجرای بعدی: {target:%Y/%m/%d %H:%M}")
                    while datetime.now() < target and not self.stop_event.is_set():
                        time.sleep(1)
                else:
                    self._log(f"⏳ استراحت {interval} دقیقه تا بررسی بعدی…")
                    for _ in range(interval * 60):
                        if self.stop_event.is_set():
                            break
                        time.sleep(1)
            self._log("⏱ نگهبان خاموش شد.", "warn")
        self._submit(job)

    def on_save(self):
        self._collect()
        self._log("💾 تنظیمات ذخیره شد.", "ok")

    def on_guide(self):
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(GUIDE_PATH))
            elif sys.platform == "darwin":
                os.system(f'open "{GUIDE_PATH}"')
            else:
                os.system(f'xdg-open "{GUIDE_PATH}"')
        except Exception as e:
            messagebox.showinfo("راهنما", f"فایل راهنما را دستی باز کن:\n{GUIDE_PATH}\n({e})")

    def on_close(self):
        if getattr(self, "tray", None) and self.tray.started:
            self.root.withdraw()
            return
        self._real_close()

    def _real_close(self):
        try:
            self.stop_event.set()
            if getattr(self, "tray", None):
                self.tray.stop()
            if self.pipe:
                self.pipe.session.stop()
        except Exception:
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass
    app = App(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
