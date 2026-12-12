# -*- coding: utf-8 -*-
"""رجیستری پیام‌رسان‌های مقصد — همه از طریق نسخهٔ وب و کنترل مرورگر.

نکته: ساختار DOM بله و روبیکا ممکن است هر زمان تغییر کند؛ بنابراین رانندهٔ
عمومی با چند استراتژی + «کمک اپراتور» طراحی شده است: اگر تشخیص خودکار شکست
خورد، برنامه از اپراتور می‌خواهد چت مقصد را باز کند و ادامه می‌دهد.
"""

PLATFORMS = {
    "telegram": {
        "label": "تلگرام",
        "base": "https://web.telegram.org",
        # ورود: QR (بار اول) — تشخیص خودکار چت با @name
        "auto_chat": True,
    },
    "bale": {
        "label": "بله",
        "base": "https://web.bale.ai",
        # ورود: شماره + کد تأیید (یا QR از اپ موبایل) — باز کردن چت معمولاً دستی
        "auto_chat": False,
    },
    "rubika": {
        "label": "روبیکا",
        "base": "https://web.rubika.ir",
        # ورود: شماره + کد تأیید — باز کردن چت معمولاً دستی
        "auto_chat": False,
    },
}


def enabled_list(cfg) -> list:
    en = cfg.get("platforms_enabled", {})
    return [k for k in ("telegram", "bale", "rubika") if en.get(k)]
