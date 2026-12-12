# -*- coding: utf-8 -*-
"""اعلان‌های دسکتاپ (Toast ویندوز) — بدون وابستگی سخت؛ در هر سیستمی بی‌خطر."""


def notify(title: str, msg: str, log=print) -> bool:
    """ارسال اعلان اگر ممکن باشد. خروجی: True اگر اعلان واقعاً نمایش داده شد."""
    try:
        import sys
        if sys.platform.startswith("win"):
            try:
                from winotify import Notification, audio
                n = Notification(app_name="E2T", title=title, msg=msg)
                n.set_audio(audio.Default, loop=False)
                n.show()
                return True
            except Exception:
                pass
            # فالبک: اعلان کلاسیک ویندوز
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, msg, f"E2T — {title}", 0x40)
                return True
            except Exception:
                pass
        log(f"🔔 {title}: {msg}")
        return False
    except Exception as e:
        log(f"(اعلان نمایش داده نشد: {e})")
        return False
