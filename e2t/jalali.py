# -*- coding: utf-8 -*-
"""تاریخ شمسی: تبدیل، پارس ورودی کاربر و پارس تاریخ پست‌های ایتا.

پیش‌نمایش وب ایتا فقط «روز + ماه» نشان می‌دهد (مثل «۱ تیر») و سال ندارد؛
سال از ترتیب پست‌ها استنتاج می‌شود (تابع resolve_post_years در اسکرپر).
"""
import re

import jdatetime

_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_FA_MAP = {ord(f): str(i) for i, f in enumerate(_FA)}
_FA_MAP.update({ord(a): str(i) for i, a in enumerate(_AR)})

MONTHS = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5,
    "شهریور": 6, "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10,
    "بهمن": 11, "اسفند": 12,
}
_MONTH_ALT = "|".join(MONTHS)
# «۱۰:۵۱ ۱ تیر» یا «۱۵ آبان» — روز + نام ماه
POST_DATE_RE = re.compile(r"(\d{1,2})\s+(" + _MONTH_ALT + r")")


def norm_digits(s: str) -> str:
    """تبدیل ارقام فارسی/عربی به لاتین."""
    return (s or "").translate(_FA_MAP).strip()


def parse_jdate(s: str):
    """پارس تاریخ ورودی کاربر؛ مثل ۱۴۰۴/۰۷/۰۱ یا 1404-7-1. خروجی (y,m,d) یا None."""
    s = norm_digits(s)
    m = re.fullmatch(r"(\d{3,4})[/\-.](\d{1,2})[/\-.](\d{1,2})", s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1300 <= y <= 1600 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    try:
        jdatetime.date(y, mo, d)
    except (ValueError, OverflowError):
        return None
    return (y, mo, d)


def parse_post_date(text: str):
    """پارس «روز + ماه» پست ایتا. خروجی (jm, jd) یا None."""
    t = norm_digits(text)
    m = POST_DATE_RE.search(t)
    if not m:
        return None
    try:
        d = int(m.group(1))
    except ValueError:
        return None
    mo = MONTHS.get(m.group(2))
    if not mo or not (1 <= d <= 31):
        return None
    return (mo, d)


def today_j():
    return jdatetime.date.today()


def j2iso(jy: int, jm: int, jd: int) -> str:
    """تبدیل به رشتهٔ ISO میلادی (مقایسه‌پذیر و ذخیره‌پذیر)."""
    g = jdatetime.date(jy, jm, jd).togregorian()
    return g.isoformat()


def range_to_iso(date_from: str, date_to: str):
    """بازهٔ ورودی کاربر → (from_iso, to_iso, from_label, to_label)."""
    f_iso = t_iso = None
    f_lbl = t_lbl = ""
    if date_from and str(date_from).strip():
        p = parse_jdate(date_from)
        if p:
            f_iso, f_lbl = j2iso(*p), f"{p[0]}/{p[1]:02d}/{p[2]:02d}"
    if date_to and str(date_to).strip():
        p = parse_jdate(date_to)
        if p:
            t_iso, t_lbl = j2iso(*p), f"{p[0]}/{p[1]:02d}/{p[2]:02d}"
    return f_iso, t_iso, f_lbl, t_lbl


def in_range(date_iso, from_iso, to_iso) -> bool:
    """پستِ بدون تاریخ داخل بازه فرض می‌شود (با هشدار در گزارش)."""
    if not date_iso:
        return True
    if from_iso and date_iso < from_iso:
        return False
    if to_iso and date_iso > to_iso:
        return False
    return True
