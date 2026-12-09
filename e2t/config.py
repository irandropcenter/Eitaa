# -*- coding: utf-8 -*-
"""تنظیمات برنامه — خواندن/نوشتن config.json در ریشهٔ پروژه."""
import json
import os
from pathlib import Path

APP_NAME = "Eitaa2Telegram"

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEBUG_DIR = DATA_DIR / "debug"
BROWSER_PROFILE_DIR = ROOT / "browser_profile"
CONFIG_PATH = ROOT / "config.json"
GUIDE_PATH = ROOT / "GUIDE.md"

DEFAULTS = {
    # نام کانال مبدا در ایتا (مثلاً برای eitaa.com/news فقط: news)
    "source_channel": "",
    # مقصد هر پیام‌رسان: "@name" یا نام کاربری یا "" (انتخاب دستی در مرورگر)
    "targets": {"telegram": "", "bale": "", "rubika": ""},
    # بازنویسی آدرس پایه (خالی = پیشفرض؛ برای تست/آینه‌های جایگزین)
    "eitaa_base": "",
    "telegram_base": "",
    "bale_base": "",
    "rubika_base": "",
    # کدام مقصدها فعال باشند
    "platforms_enabled": {"telegram": True, "bale": False, "rubika": False},
    # مکث بین هر آپلود (ثانیه) — برای جلوگیری از فلود
    "delay_seconds": 12,
    # مرورگر: auto | chrome | edge | brave | chromium
    "browser": "auto",
    # نسخهٔ وب تلگرام: auto | k | a
    "web_version": "auto",
    # درج برچسب «هدایت شده از ...» برای پست‌های فورواردی ایتا
    "copy_forward_labels": True,
    # بازهٔ تاریخ شمسی استخراج (مثل ۱۴۰۴/۰۷/۰۱) — خالی = بدون محدودیت
    "date_from": "",
    "date_to": "",
    # قوانین تبدیل لینک/آیدی: [{"find": "...", "to": {"telegram": "...", "bale": "...", "rubika": "..."}}]
    "replacements": [],
    # ── سیاست متن و کنترل ارسال ──
    "keywords_include": "",      # ویرگول‌جدا: فقط پست‌های حاوی دست‌کم یکی
    "keywords_exclude": "",      # ویرگول‌جدا: پست‌های حاوی هر کدام رد شوند
    "keyword_mode": "simple",    # simple | regex
    "watermark": "",             # مثلاً «📥 {channel} | 🗓 {date}»
    "strip_patterns": "",        # regex های حذف (مثلاً امضای انتهای پست)
    "dry_run": False,            # شبیه‌سازی بدون ارسال واقعی
    "daily_cap": 0,              # سقف ارسال در روز (۰ = بی‌نهایت)
    "max_media_mb": 0,           # رد هر فایل بزرگ‌تر (۰ = بدون سقف)
    "max_total_mb": 0,           # سقف حجم کل هر اجرا (۰ = بدون سقف)
    "rich_paste": True,          # حفظ بولد/لینک با paste غنی
    "compress_media": False,     # فشرده‌سازی رسانهٔ بزرگ (اگر ffmpeg باشد)
    "compress_max_mb": 20,       # از چند مگابایت فشرده شود
    "upload_timeout": 600,       # حداکثر انتظار تأیید ارسال هر پست (ثانیه)
    # ── نگهبان/زمان‌بندی ──
    "watch_mode": False,
    "watch_interval_minutes": 15,
    "schedule_at": "",           # «۰۲:۳۰» = هر روز ساعت ۲:۳۰ (خالی = خاموش)
    "log_files": True,           # لاگ روزانه در logs/
    "minimize_to_tray": True,    # بستن پنجره → کوچک شدن در آیکون سیستم (اگر pystray باشد)
    # ── پروفایل‌های شغلی ──
    "jobs": [],
    "active_job": 0,
    # حداکثر صفحه برای دانلود (۰ = بی‌نهایت — کل تاریخچه)
    "max_pages": 0,
    # مکث بین صفحات ایتا (ثانیه)
    "eitaa_page_delay": 0.6,
    "debug": False,
}


def ensure_dirs():
    for d in (DATA_DIR, DEBUG_DIR, BROWSER_PROFILE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base: dict, user: dict) -> dict:
    out = dict(base)
    for k, v in (user or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _merge(out[k], v)
        elif k in out:
            out[k] = v
    return out


def load() -> dict:
    ensure_dirs()
    cfg = dict(DEFAULTS)
    cfg["targets"] = dict(DEFAULTS["targets"])
    cfg["platforms_enabled"] = dict(DEFAULTS["platforms_enabled"])
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                # مهاجرت از نسخهٔ قدیمی (target تکی)
                if "target" in user and "targets" not in user:
                    user["targets"] = {"telegram": user.pop("target"), "bale": "", "rubika": ""}
                    user["platforms_enabled"] = {"telegram": True, "bale": False, "rubika": False}
                cfg = _merge(cfg, user)
        except Exception:
            pass
    return cfg


def save(cfg: dict):
    ensure_dirs()
    out = {}
    for k, dv in DEFAULTS.items():
        v = cfg.get(k, dv)
        if isinstance(dv, dict):
            out[k] = _merge(dv, v if isinstance(v, dict) else {})
        else:
            out[k] = v
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)
